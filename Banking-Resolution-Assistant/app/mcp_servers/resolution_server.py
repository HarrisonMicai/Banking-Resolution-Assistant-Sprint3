from __future__ import annotations
from mcp.server.fastmcp import FastMCP

from app.mcp_servers.storage import (
    create_draft, get_draft, update_draft_status, record_event, revise_draft,
    save_guard_review, list_guard_reviews, save_guard_report,
)
from app.observability.events import log_event
from app.observability.tracing import get_tracer

tracer = get_tracer()


def create_resolution_draft(
    complaint_id: int,
    recommendation: str,
    evidence_json: str | list[dict] | dict = "[]",
    proposed_amount: float | None = None,
) -> dict:
    """Save a non-binding draft. Evidence may be an object, a list of objects, or a JSON-encoded list."""
    import json
    with tracer.start_as_current_span("mcp.create_resolution_draft"):
        try:
            evidence = json.loads(evidence_json) if isinstance(evidence_json, str) else evidence_json
            if isinstance(evidence, dict):
                evidence = [evidence]
            if not isinstance(evidence, list) or not all(isinstance(item, dict) for item in evidence):
                raise ValueError("evidence_json must contain an object or list of objects")
        except json.JSONDecodeError as exc:
            raise ValueError("evidence_json must be valid JSON") from exc
        result = create_draft(
            complaint_id, recommendation, evidence, proposed_amount
        )
        log_event("mcp.draft_created", complaint_id=complaint_id,
                  draft_id=result["draft_id"])
        return {**result, "recommendation": recommendation}


def get_resolution_draft(draft_id: str) -> dict:
    """Read the saved draft to verify it matches the review state."""
    return get_draft(draft_id)


def embed_resolution_draft(draft_id: str) -> dict:
    """Generate and store an embedding for a saved draft in the separate draft collection (never the policy collection)."""
    with tracer.start_as_current_span("mcp.embed_resolution_draft"):
        from app.mcp_servers.draft_embeddings import embed_draft
        result = embed_draft(draft_id)
        log_event("mcp.draft_embedded", draft_id=draft_id)
        return result


def revise_resolution_draft(draft_id: str, recommendation: str) -> dict:
    """Revise the text of a draft that is still pending analyst review. Fails once human review has begun."""
    with tracer.start_as_current_span("mcp.revise_resolution_draft"):
        result = revise_draft(draft_id, recommendation)
        log_event("mcp.draft_revised", draft_id=draft_id)
        return result


def record_guard_review(
    complaint_id: int,
    draft_id: str,
    iteration: int,
    passed: bool,
    findings: list[str],
) -> dict:
    """Save one Guard review iteration for a complaint. Findings only; never changes the complaint."""
    with tracer.start_as_current_span("mcp.record_guard_review"):
        result = save_guard_review(complaint_id, draft_id, iteration, passed, findings)
        log_event("mcp.guard_review_recorded", complaint_id=complaint_id,
                  iteration=iteration, passed=passed)
        return result


def get_guard_reviews(complaint_id: int, draft_id: str) -> list[dict]:
    """Read saved Guard review iterations for one complaint draft."""
    return list_guard_reviews(complaint_id, draft_id)


def save_guard_report_tool(
    complaint_id: int,
    draft_id: str,
    summary: str,
    recommendations: list[str],
    policy_gaps: list[str],
) -> dict:
    """Save the Report Guard's structured recommendations for human review."""
    with tracer.start_as_current_span("mcp.save_guard_report"):
        result = save_guard_report(
            complaint_id, draft_id, summary, recommendations, policy_gaps
        )
        log_event("mcp.guard_report_saved", complaint_id=complaint_id,
                  report_id=result["report_id"])
        return {**result, "summary": summary,
                "recommendations": recommendations,
                "policy_gaps": policy_gaps}


def record_escalation(
    complaint_id: int,
    draft_id: str,
    reason: str,
    requested_by: str,
) -> dict:
    """Record an escalation request for supervisor review; does not resolve or close the complaint."""
    with tracer.start_as_current_span("mcp.record_escalation"):
        result = update_draft_status(draft_id, "AWAITING_SUPERVISOR_REVIEW")
        record_event(complaint_id, draft_id, "ESCALATION_REQUESTED",
                     requested_by, "analyst", "escalate", reason)
        log_event("mcp.escalation_recorded", complaint_id=complaint_id,
                  draft_id=draft_id)
        return result


def record_human_decision(
    complaint_id: int,
    draft_id: str,
    decision: str,
    rationale: str,
    reviewer_id: str,
    reviewer_role: str,
) -> dict:
    """Record a human review decision on a draft; never performs a refund, account adjustment, or case closure."""
    if decision not in {"approve", "reject"}:
        raise ValueError("decision must be approve or reject")
    if reviewer_role != "supervisor":
        raise ValueError("only a supervisor may record an approval or rejection")
    if not reviewer_id.strip():
        raise ValueError("reviewer_id is required")
    with tracer.start_as_current_span("mcp.record_human_decision"):
        status = "HUMAN_APPROVED_DRAFT" if decision == "approve" else "HUMAN_REJECTED_DRAFT"
        result = update_draft_status(draft_id, status)
        record_event(complaint_id, draft_id, "HUMAN_DECISION",
                     reviewer_id, reviewer_role, decision, rationale)
        log_event("mcp.human_decision_recorded", complaint_id=complaint_id,
                  draft_id=draft_id, decision=decision, reviewer_role=reviewer_role)
        return result


def create_mcp_server() -> FastMCP:
    server = FastMCP("Resolution Draft and Human Decision Server", stateless_http=True, json_response=True)
    for tool in (
        create_resolution_draft, get_resolution_draft, embed_resolution_draft,
        revise_resolution_draft, record_guard_review, get_guard_reviews,
        save_guard_report_tool, record_escalation, record_human_decision,
    ):
        server.add_tool(tool)
    return server


mcp = create_mcp_server()
