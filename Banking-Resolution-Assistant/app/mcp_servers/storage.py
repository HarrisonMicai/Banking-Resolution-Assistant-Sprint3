from __future__ import annotations
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

DB_PATH = Path(os.getenv("SPRINT3_STATE_DB", "app/sprint3_state.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def initialize():
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS resolution_drafts (
                draft_id TEXT PRIMARY KEY,
                complaint_id INTEGER NOT NULL,
                recommendation TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                proposed_amount REAL,
                status TEXT NOT NULL DEFAULT 'PENDING_ANALYST_REVIEW',
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workflow_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id INTEGER NOT NULL,
                draft_id TEXT,
                event_type TEXT NOT NULL,
                actor_id TEXT,
                actor_role TEXT,
                decision TEXT,
                rationale TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guard_reviews (
                review_id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id INTEGER NOT NULL,
                iteration INTEGER NOT NULL,
                passed INTEGER NOT NULL,
                findings_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guard_reports (
                report_id TEXT PRIMARY KEY,
                complaint_id INTEGER NOT NULL,
                summary TEXT NOT NULL,
                recommendations_json TEXT NOT NULL,
                policy_gaps_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guard_jobs (
                complaint_id INTEGER PRIMARY KEY,
                thread_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                last_error TEXT
            )
        """)
        for table in ("guard_reviews", "guard_reports"):
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "draft_id" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN draft_id TEXT")


def _validate_draft(conn, complaint_id: int, draft_id: str):
    if not draft_id or not conn.execute(
        "SELECT 1 FROM resolution_drafts WHERE complaint_id=? AND draft_id=?",
        (complaint_id, draft_id),
    ).fetchone():
        raise ValueError("Draft not found for complaint")


def register_guard_job(complaint_id: int):
    initialize()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        previously_reviewed = conn.execute(
            "SELECT 1 FROM guard_reviews WHERE complaint_id=? LIMIT 1", (complaint_id,)
        ).fetchone()
        conn.execute(
            """INSERT OR IGNORE INTO guard_jobs
               (complaint_id, thread_id, status, updated_at) VALUES (?, ?, ?, ?)""",
            (complaint_id, str(uuid4()), "legacy_reviewed" if previously_reviewed else "pending", now),
        )


def claim_guard_job(complaint_id: int):
    initialize()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE guard_jobs SET status='running', attempts=attempts+1, updated_at=?
               WHERE complaint_id=? AND status='pending' AND attempts < 3""",
            (now, complaint_id),
        )
        if cur.rowcount != 1:
            return None
        return dict(conn.execute(
            "SELECT * FROM guard_jobs WHERE complaint_id=?", (complaint_id,)
        ).fetchone())


def finish_guard_job(complaint_id: int, status: str, error: str | None = None):
    if status not in {"awaiting_review", "completed", "abstained", "retry", "failed"}:
        raise ValueError("Invalid job status")
    initialize()
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE guard_jobs SET status=?, last_error=?, updated_at=?
               WHERE complaint_id=? AND status='running'""",
            (status, error, datetime.now(timezone.utc).isoformat(), complaint_id),
        )
        if cur.rowcount != 1:
            raise ValueError("Guard job is not running")


def save_guard_review(complaint_id: int, draft_id: str, iteration: int, passed: bool,
                      findings: list[str]):
    initialize()
    with _connect() as conn:
        _validate_draft(conn, complaint_id, draft_id)
        conn.execute(
            """INSERT INTO guard_reviews
               (complaint_id, draft_id, iteration, passed, findings_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (complaint_id, draft_id, iteration, int(passed), json.dumps(findings),
             datetime.now(timezone.utc).isoformat()),
        )
    return {"complaint_id": complaint_id, "draft_id": draft_id, "iteration": iteration,
            "passed": passed, "findings": findings}


def list_guard_reviews(complaint_id: int, draft_id: str):
    initialize()
    with _connect() as conn:
        _validate_draft(conn, complaint_id, draft_id)
        rows = conn.execute(
            """SELECT iteration, passed, findings_json, created_at
               FROM guard_reviews WHERE complaint_id=? AND draft_id=? ORDER BY review_id""",
            (complaint_id, draft_id),
        ).fetchall()
    return [
        {"iteration": r["iteration"], "passed": bool(r["passed"]),
         "findings": json.loads(r["findings_json"]),
         "created_at": r["created_at"]}
        for r in rows
    ]


def last_reviewed_complaint_id() -> int:
    initialize()
    with _connect() as conn:
        row = conn.execute(
            "SELECT MAX(complaint_id) AS m FROM guard_reviews"
        ).fetchone()
    return row["m"] or 0


def save_guard_report(complaint_id: int, draft_id: str, summary: str,
                      recommendations: list[str], policy_gaps: list[str]):
    initialize()
    report_id = str(uuid4())
    with _connect() as conn:
        _validate_draft(conn, complaint_id, draft_id)
        conn.execute(
            """INSERT INTO guard_reports
               (report_id, complaint_id, draft_id, summary, recommendations_json,
                policy_gaps_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (report_id, complaint_id, draft_id, summary, json.dumps(recommendations),
             json.dumps(policy_gaps),
             datetime.now(timezone.utc).isoformat()),
        )
    return {"report_id": report_id, "complaint_id": complaint_id, "draft_id": draft_id}


def create_draft(
    complaint_id: int, recommendation: str,
    evidence: list[dict], proposed_amount: float | None = None,
):
    initialize()
    draft_id = str(uuid4())
    with _connect() as conn:
        conn.execute(
            """INSERT INTO resolution_drafts
               (draft_id, complaint_id, recommendation, evidence_json,
                proposed_amount, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (draft_id, complaint_id, recommendation,
             json.dumps(evidence), proposed_amount,
             datetime.now(timezone.utc).isoformat()),
        )
    return {"draft_id": draft_id, "status": "PENDING_ANALYST_REVIEW"}


def get_draft(draft_id: str) -> dict:
    initialize()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM resolution_drafts WHERE draft_id=?", (draft_id,)
        ).fetchone()
    if row is None:
        raise ValueError("Draft not found")
    return dict(row)



def revise_draft(draft_id: str, recommendation: str):
    """Revise a draft that is pending analyst review or has been returned for revisions."""
    initialize()

    if not recommendation.strip():
        raise ValueError("recommendation must not be empty")

    with _connect() as conn:
        cur = conn.execute(
            """UPDATE resolution_drafts
               SET recommendation=?, status='PENDING_ANALYST_REVIEW'
               WHERE draft_id=?
               AND status IN ('PENDING_ANALYST_REVIEW', 'REVISION_REQUESTED')""",
            (recommendation, draft_id),
        )

        if cur.rowcount == 0:
            raise ValueError(
                "Draft not found or is not currently editable"
            )

    return {
        "draft_id": draft_id,
        "status": "PENDING_ANALYST_REVIEW",
    }



def update_draft_status(draft_id: str, status: str):
    initialize()
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE resolution_drafts SET status=? WHERE draft_id=?",
            (status, draft_id),
        )
        if cur.rowcount == 0:
            raise ValueError("Draft not found")
    return {"draft_id": draft_id, "status": status}


def record_event(complaint_id: int, draft_id: str | None, event_type: str,
                 actor_id: str, actor_role: str, decision: str = "",
                 rationale: str = ""):
    initialize()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO workflow_events
               (complaint_id, draft_id, event_type, actor_id, actor_role,
                decision, rationale, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (complaint_id, draft_id, event_type, actor_id, actor_role,
             decision, rationale, datetime.now(timezone.utc).isoformat()),
        )


def list_escalated_complaint_ids() -> list[int]:
    """Return every complaint that has ever been escalated for supervisor review."""
    initialize()

    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT complaint_id
            FROM workflow_events
            WHERE event_type = 'ESCALATION_REQUESTED'
            ORDER BY complaint_id DESC
            """
        ).fetchall()

    return [row["complaint_id"] for row in rows]

