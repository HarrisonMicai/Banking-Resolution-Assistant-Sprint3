import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.prompt_chain import _parse_tool_content
from app.database.base import Base
from app.main import app
from app.mcp_servers import apps, operational_server, policy_server, storage
from app.models import Account, Complaint, ComplaintCategory, ComplaintPriority, Customer


HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _request(client, server, method, params=None):
    response = client.post(
        f"/mcp/{server}/mcp",
        headers=HEADERS,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert "error" not in result, result
    return result["result"]


def test_mcp_tools_remain_available_after_lifespan_restart(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions.begin() as db:
        db.add(Customer(customer_id=1, name="Synthetic", email="test@example.invalid"))
        db.add(Account(account_id=1, customer_id=1, account_type="CHECKING", balance=0))
        db.add(Complaint(complaint_id=1, customer_id=1, account_id=1,
                         category=ComplaintCategory.BILLING, priority=ComplaintPriority.HIGH,
                         description="Synthetic complaint"))
    monkeypatch.setattr(operational_server, "SessionLocal", sessions)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "state.db")

    class SyntheticRetrieval:
        def retrieve(self, query, top_k, access_label, rerank):
            if access_label != "Internal":
                return []
            return [{
                "text": "Synthetic policy", "score": 1.0,
                "metadata": {"source_id": "test-policy", "status": "Approved",
                             "access_label": "Internal"},
            }]

    monkeypatch.setattr(policy_server, "RetrievalService", SyntheticRetrieval)

    draft_id = None
    for iteration in range(2):
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            for server, tool_name in (
                ("operational", "get_complaint_case"),
                ("policy", "search_approved_policies"),
                ("resolution", "get_resolution_draft"),
            ):
                tools = _request(client, server, "tools/list")["tools"]
                assert tool_name in {tool["name"] for tool in tools}
            complaint = _request(client, "operational", "tools/call", {
                "name": "get_complaint_case", "arguments": {"complaint_id": 1},
            })
            assert complaint["isError"] is False
            assert _parse_tool_content(complaint["content"])["complaint_id"] == 1
            policy = _request(client, "policy", "tools/call", {
                "name": "search_approved_policies", "arguments": {"query": "billing"},
            })
            assert policy["isError"] is False
            assert "test-policy" in str(_parse_tool_content(policy["content"]))
            if iteration == 0:
                draft = _request(client, "resolution", "tools/call", {
                    "name": "create_resolution_draft",
                    "arguments": {"complaint_id": 1, "recommendation": "Synthetic review"},
                })
                assert draft["isError"] is False
                draft_id = _parse_tool_content(draft["content"])["draft_id"]
            else:
                draft = _request(client, "resolution", "tools/call", {
                    "name": "get_resolution_draft", "arguments": {"draft_id": draft_id},
                })
                assert draft["isError"] is False
                assert _parse_tool_content(draft["content"])["recommendation"] == "Synthetic review"
    engine.dispose()


def test_partial_mcp_startup_failure_allows_later_restart(monkeypatch):
    original = apps._SERVERS["policy"]

    def fail():
        raise RuntimeError("synthetic startup failure")

    monkeypatch.setitem(apps._SERVERS, "policy", fail)
    with pytest.raises(ExceptionGroup) as error:
        with TestClient(app, base_url="http://127.0.0.1:8000"):
            pass
    assert error.group_contains(RuntimeError, match="synthetic startup failure")
    assert not hasattr(app.state, "mcp_apps")

    monkeypatch.setitem(apps._SERVERS, "policy", original)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        tools = _request(client, "policy", "tools/list")["tools"]
        assert any(tool["name"] == "search_approved_policies" for tool in tools)
