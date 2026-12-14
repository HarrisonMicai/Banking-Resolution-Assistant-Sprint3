
from __future__ import annotations

from typing import Any, TypedDict


class ComplaintWorkflowState(TypedDict, total=False):
    complaint_id: int
    proposed_amount: float | None
    initial_review_stage: str
    actor_id: str
    actor_role: str


    # Investigation
    investigation: str
    review_action: str
    collected_evidence: dict[str, Any]
    selected_policy_source_ids: list[str]
    selected_policy_reasons: dict[str, str]

    # Resolution draft
    recommendation: str | None
    missing_information: list[str]
    evidence: list[dict[str, Any]]
    draft_id: str

    # Guard
    guard_iteration: int
    guard_passed: bool
    guard_findings: list[str]
    policy_validation: dict[str, Any]

    # Report
    report_id: str
    guard_report: dict[str, Any]

    # Human review
    pending_review: str
    analyst_decision: dict[str, Any]
    supervisor_decision: dict[str, Any]

    # Workflow status
    status: str
    events: list[str]
    error: str

    # Revision handling
    rejection_rationale: str
    revision_count: int
    revision_notes: str
    revised_recommendation: str


    escalation_result: str
    decision_result: str