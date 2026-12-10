from app.mcp_servers import storage
import asyncio
import sqlite3
import pytest


def test_storage_connection_rolls_back_and_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    storage.initialize()
    with pytest.raises(ValueError):
        with storage._connect() as conn:
            conn.execute(
                "INSERT INTO guard_jobs (complaint_id, thread_id, status, updated_at) VALUES (1, 't', 'pending', 'now')"
            )
            raise ValueError("abort")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
    with storage._connect() as check:
        assert check.execute("SELECT COUNT(*) FROM guard_jobs").fetchone()[0] == 0


def test_create_draft_and_record_human_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    draft = storage.create_draft(
        1, "Review the disputed fee under the approved policy.", []
    )
    assert draft["draft_id"]
    assert draft["status"] == "PENDING_ANALYST_REVIEW"

    result = storage.update_draft_status(
        draft["draft_id"], "HUMAN_APPROVED_DRAFT"
    )
    assert result["status"] == "HUMAN_APPROVED_DRAFT"

    storage.record_event(
        1, draft["draft_id"], "HUMAN_DECISION",
        "analyst-1", "analyst", "approve", "Reviewed evidence",
    )


def test_unknown_draft_cannot_be_updated(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    try:
        storage.update_draft_status("missing", "APPROVED")
        assert False, "Expected missing draft to fail"
    except ValueError as exc:
        assert "Draft not found" in str(exc)


def test_guard_reviews_and_report_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    draft_id = storage.create_draft(7, "Recommendation", [])["draft_id"]
    storage.save_guard_review(7, draft_id, 1, False, ["Missing policy citation"])
    storage.save_guard_review(7, draft_id, 2, True, [])

    reviews = storage.list_guard_reviews(7, draft_id)
    assert [r["iteration"] for r in reviews] == [1, 2]
    assert reviews[0]["findings"] == ["Missing policy citation"]
    assert reviews[1]["passed"] is True
    assert storage.last_reviewed_complaint_id() == 7

    report = storage.save_guard_report(7, draft_id, "Resolved", ["Cite policy"], [])
    assert report["report_id"]


def test_guard_records_are_scoped_to_draft_and_validate_ownership(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    first = storage.create_draft(7, "First", [])["draft_id"]
    second = storage.create_draft(7, "Second", [])["draft_id"]
    storage.save_guard_review(7, first, 1, False, ["Old finding"])
    storage.save_guard_review(7, second, 1, True, [])
    assert storage.list_guard_reviews(7, first)[0]["findings"] == ["Old finding"]
    assert storage.list_guard_reviews(7, second)[0]["findings"] == []
    report = storage.save_guard_report(7, second, "New", [], [])
    with storage._connect() as conn:
        assert conn.execute(
            "SELECT draft_id FROM guard_reports WHERE report_id=?", (report["report_id"],)
        ).fetchone()["draft_id"] == second
    for draft_id, complaint_id in ((first, 8), ("missing", 7), ("", 7)):
        with pytest.raises(ValueError, match="Draft not found"):
            storage.list_guard_reviews(complaint_id, draft_id)
        with pytest.raises(ValueError, match="Draft not found"):
            storage.save_guard_review(complaint_id, draft_id, 1, True, [])
        with pytest.raises(ValueError, match="Draft not found"):
            storage.save_guard_report(complaint_id, draft_id, "New", [], [])


def test_legacy_guard_records_remain_unscoped(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setattr(storage, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE guard_reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL,
            iteration INTEGER NOT NULL, passed INTEGER NOT NULL, findings_json TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        conn.execute("INSERT INTO guard_reviews VALUES (1, 7, 1, 0, '[\"old\"]', 'old')")
        conn.execute("""CREATE TABLE guard_reports (
            report_id TEXT PRIMARY KEY, complaint_id INTEGER NOT NULL, summary TEXT NOT NULL,
            recommendations_json TEXT NOT NULL, policy_gaps_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
        conn.execute("INSERT INTO guard_reports VALUES ('old', 7, 'old', '[]', '[]', 'old')")
    storage.initialize()
    storage.initialize()
    draft_id = storage.create_draft(7, "New", [])["draft_id"]
    assert storage.list_guard_reviews(7, draft_id) == []
    with storage._connect() as conn:
        assert conn.execute("SELECT draft_id FROM guard_reviews").fetchone()["draft_id"] is None
        assert conn.execute("SELECT draft_id FROM guard_reports").fetchone()["draft_id"] is None


def test_guard_mcp_schemas_and_calls_use_draft_scope(tmp_path, monkeypatch):
    from app.mcp_servers import resolution_server

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    monkeypatch.setattr(resolution_server, "log_event", lambda *args, **kwargs: None)
    draft_id = storage.create_draft(7, "New", [])["draft_id"]

    async def run():
        tools = {item.name: item for item in await resolution_server.mcp.list_tools()}
        for name in ("record_guard_review", "get_guard_reviews", "save_guard_report_tool"):
            assert "draft_id" in tools[name].inputSchema["required"]
        await resolution_server.mcp.call_tool("record_guard_review", {
            "complaint_id": 7, "draft_id": draft_id, "iteration": 1,
            "passed": False, "findings": ["Scoped"],
        })
        await resolution_server.mcp.call_tool("save_guard_report_tool", {
            "complaint_id": 7, "draft_id": draft_id, "summary": "Scoped",
            "recommendations": [], "policy_gaps": [],
        })
        assert storage.list_guard_reviews(7, draft_id)[0]["findings"] == ["Scoped"]
        with storage._connect() as conn:
            assert conn.execute("SELECT draft_id FROM guard_reports").fetchone()["draft_id"] == draft_id

    asyncio.run(run())


def test_revise_draft_only_before_human_review(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    draft_id = storage.create_draft(1, "v1", [])["draft_id"]
    storage.revise_draft(draft_id, "v2")
    assert storage.get_draft(draft_id)["recommendation"] == "v2"

    storage.update_draft_status(draft_id, "AWAITING_SUPERVISOR_REVIEW")
    try:
        storage.revise_draft(draft_id, "v3")
        assert False, "Expected revision after review began to fail"
    except ValueError as exc:
        assert "no longer editable" in str(exc)


def test_embed_draft_uses_separate_collection(tmp_path, monkeypatch):
    from app.mcp_servers import draft_embeddings

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    draft_id = storage.create_draft(5, "Refund fee", [])["draft_id"]

    class FakeCollection:
        def upsert(self, **kwargs):
            self.kwargs = kwargs

    collection = FakeCollection()
    result = draft_embeddings.embed_draft(
        draft_id, embedder=lambda text: [0.1, 0.2], collection=collection
    )
    assert result["collection"] == "resolution_drafts"
    assert collection.kwargs["ids"] == [draft_id]
    assert collection.kwargs["metadatas"][0]["source_type"] == "ai_draft"


def test_guard_jobs_do_not_automatically_retry_uncertain_work(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    storage.register_guard_job(10)
    first = storage.claim_guard_job(10)
    assert first["attempts"] == 1
    assert storage.claim_guard_job(10) is None
    storage.finish_guard_job(10, "retry", "TimeoutError")
    assert storage.claim_guard_job(10) is None
    storage.register_guard_job(10)
    assert storage.claim_guard_job(10) is None


def test_existing_guard_review_is_not_reprocessed(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    draft_id = storage.create_draft(4, "Recommendation", [])["draft_id"]
    storage.save_guard_review(4, draft_id, 1, False, ["Review incomplete"])
    storage.register_guard_job(4)
    assert storage.claim_guard_job(4) is None


def test_draft_tool_accepts_structured_or_encoded_evidence(tmp_path, monkeypatch):
    from app.mcp_servers.resolution_server import create_resolution_draft

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    for evidence in ({"source_id": "p1"}, [{"source_id": "p1"}], '[{"source_id": "p1"}]'):
        draft = create_resolution_draft(1, "Recommendation", evidence)
        assert storage.get_draft(draft["draft_id"])["evidence_json"] == '[{"source_id": "p1"}]'


@pytest.mark.parametrize("amount", [None, 25.0])
def test_draft_mcp_accepts_workflow_amount(tmp_path, monkeypatch, amount):
    from app.mcp_servers import resolution_server

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sprint3.db")
    monkeypatch.setattr(resolution_server, "log_event", lambda *args, **kwargs: None)
    asyncio.run(resolution_server.mcp.call_tool("create_resolution_draft", {
        "complaint_id": 1, "recommendation": "Recommendation",
        "evidence_json": {"source_id": "p1"}, "proposed_amount": amount,
    }))
    with storage._connect() as conn:
        row = conn.execute(
            "SELECT complaint_id, proposed_amount, evidence_json FROM resolution_drafts"
        ).fetchone()
    assert row["complaint_id"] == 1
    assert row["proposed_amount"] == amount
    assert row["evidence_json"] == '[{"source_id": "p1"}]'
