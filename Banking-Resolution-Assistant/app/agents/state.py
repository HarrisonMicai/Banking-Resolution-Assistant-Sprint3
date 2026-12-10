from __future__ import annotations
from typing import Any, TypedDict


class ComplaintWorkflowState(TypedDict, total=False):
    complaint_id: int
    proposed_amount: float | None
    initial_review_stage: str
    actor_id: str
    actor_role: str
    investigation: str
    review_action: str
    collected_evidence: dict[str, Any]
    recommendation: str | None
    missing_information: list[str]
    evidence: list[dict[str, Any]]
    draft_id: str
    guard_iteration: int
    guard_passed: bool
    guard_findings: list[str]
    report_id: str
    guard_report: dict[str, Any]
    pending_review: str
    analyst_decision: dict[str, Any]
    supervisor_decision: dict[str, Any]
    status: str
    events: list[str]
    error: str
