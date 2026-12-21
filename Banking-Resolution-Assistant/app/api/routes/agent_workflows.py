from __future__ import annotations
from app.mcp_servers.storage import list_escalated_complaint_ids

from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from langgraph.types import Command

from app.agents.graph import build_graph
from app.agents.prompt_chain import is_evidence_only_review
from app.security.permissions import require_role, validate_decision
from app.observability.events import log_event


router = APIRouter(prefix="/agent", tags=["Sprint 3 Agent Workflow"])


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class WorkflowStartRequest(BaseModel):
    complaint_id: int = Field(gt=0)
    proposed_amount: float | None = Field(default=None, ge=0)
    thread_id: str | None = None


class WorkflowResumeRequest(BaseModel):
    decision: str
    rationale: str = Field(default="", max_length=2000)


class WorkflowRevisionRequest(BaseModel):
    revised_recommendation: str = Field(min_length=1, max_length=10000)
    rationale: str = Field(default="", max_length=2000)


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def _thread_config(thread_id: str):
    return {"configurable": {"thread_id": thread_id}}


def _public_result(result: dict):
    public = dict(result)

    interrupts = public.get("__interrupt__", [])

    if interrupts:
        public["__interrupt__"] = [
            {
                "id": getattr(item, "id", None),
                "value": getattr(item, "value", item),
            }
            for item in interrupts
        ]

    return public


# --------------------------------------------------
# START WORKFLOW
# --------------------------------------------------

@router.post("/workflows")
async def start_workflow(
    payload: WorkflowStartRequest,
    x_actor_id: str = Header(..., alias="X-Actor-ID"),
    x_actor_role: str = Header(..., alias="X-Actor-Role"),
):
    require_role(x_actor_role, {"analyst", "supervisor"})

    thread_id = payload.thread_id or str(uuid4())

    graph = await build_graph()

    snapshot = await graph.aget_state(_thread_config(thread_id))

    if snapshot and snapshot.values:
        raise HTTPException(
            status_code=409,
            detail="Workflow thread already exists; use a new thread ID",
        )

    log_event(
        "workflow.started",
        thread_id=thread_id,
        complaint_id=payload.complaint_id,
        actor_id=x_actor_id,
        actor_role=x_actor_role,
    )

    result = await graph.ainvoke(
        {
            "complaint_id": payload.complaint_id,
            "proposed_amount": payload.proposed_amount,
            "actor_id": x_actor_id,
            "actor_role": x_actor_role,
            "events": [],
            "status": "started",
        },
        config=_thread_config(thread_id),
    )

    return {
        "thread_id": thread_id,
        **_public_result(result),
    }


# --------------------------------------------------
# RESUME HUMAN REVIEW
# --------------------------------------------------

@router.post("/workflows/{thread_id}/resume")
async def resume_workflow(
    thread_id: str,
    payload: WorkflowResumeRequest,
    x_actor_id: str = Header(..., alias="X-Actor-ID"),
    x_actor_role: str = Header(..., alias="X-Actor-Role"),
):
    require_role(x_actor_role, {"analyst", "supervisor"})

    graph = await build_graph()

    snapshot = await graph.aget_state(_thread_config(thread_id))

    if not snapshot or not snapshot.values:
        raise HTTPException(
            status_code=404,
            detail="Workflow thread not found",
        )

    if not snapshot.interrupts:
        raise HTTPException(
            status_code=409,
            detail="Workflow is not awaiting human review",
        )

    if not is_evidence_only_review(snapshot.values):
        raise HTTPException(
            status_code=409,
            detail=(
                "Legacy or changed draft requires manual reconciliation; "
                "start a new workflow"
            ),
        )

    expected = snapshot.values.get("pending_review")

    if expected == "supervisor_review":
        require_role(x_actor_role, {"supervisor"})

    elif expected == "analyst_review":
        require_role(x_actor_role, {"analyst", "supervisor"})

    else:
        raise HTTPException(
            status_code=409,
            detail="Workflow is not awaiting human review",
        )

    decision = validate_decision(payload.decision, expected)

    resume_value = {
        "decision": decision,
        "rationale": payload.rationale,
        "reviewer_id": x_actor_id,
        "reviewer_role": x_actor_role,
    }

    log_event(
        "workflow.review_submitted",
        thread_id=thread_id,
        actor_id=x_actor_id,
        actor_role=x_actor_role,
        review_stage=expected,
        decision=decision,
    )

    result = await graph.ainvoke(
        Command(resume=resume_value),
        config=_thread_config(thread_id),
    )

    return {
        "thread_id": thread_id,
        **_public_result(result),
    }


# --------------------------------------------------
# SUBMIT ANALYST REVISION
# --------------------------------------------------

@router.post(
    "/workflows/{thread_id}/revise",
    responses={
        422: {
            "description": "Revised recommendation cannot be empty."
        },
        409: {
            "description": (
                "Workflow is not in a state that accepts an analyst revision."
            )
        }
    },
)
async def revise_workflow(
    thread_id: str,
    payload: WorkflowRevisionRequest,
    x_actor_id: str = Header(..., alias="X-Actor-ID"),
    x_actor_role: str = Header(..., alias="X-Actor-Role"),
):
    # Only analysts can submit revised recommendations.
    require_role(x_actor_role, {"analyst"})

    revised_recommendation = payload.revised_recommendation.strip()

    if not revised_recommendation:
        raise HTTPException(
            status_code=422,
            detail="Revised recommendation cannot be empty.",
        )

    graph = await build_graph()

    snapshot = await graph.aget_state(_thread_config(thread_id))

    if not snapshot or not snapshot.values:
        raise HTTPException(
            status_code=404,
            detail="Workflow thread not found.",
        )

    if not snapshot.interrupts:
        raise HTTPException(
            status_code=409,
            detail="Workflow is not awaiting an analyst revision.",
        )

    if not is_evidence_only_review(snapshot.values):
        raise HTTPException(
            status_code=409,
            detail=(
                "Draft requires manual reconciliation; "
                "revision cannot be submitted."
            ),
        )

    expected = snapshot.values.get("pending_review")

    if expected != "analyst_revision":
        raise HTTPException(
            status_code=409,
            detail="Workflow is not currently awaiting an analyst revision.",
        )

    draft_id = snapshot.values.get("draft_id")

    if not draft_id:
        raise HTTPException(
            status_code=409,
            detail="No resolution draft is associated with this workflow.",
        )

    resume_value = {
        "revised_recommendation": revised_recommendation,
        "rationale": payload.rationale,
        "reviewer_id": x_actor_id,
        "reviewer_role": x_actor_role,
    }

    log_event(
        "workflow.revision_submitted",
        thread_id=thread_id,
        complaint_id=snapshot.values.get("complaint_id"),
        draft_id=draft_id,
        actor_id=x_actor_id,
        actor_role=x_actor_role,
    )

    result = await graph.ainvoke(
        Command(resume=resume_value),
        config=_thread_config(thread_id),
    )

    return {
        "thread_id": thread_id,
        **_public_result(result),
    }


# --------------------------------------------------
# SUPERVISOR DASHBOARD
# --------------------------------------------------

@router.get("/supervisor/complaint-ids")
async def get_supervisor_complaint_ids(
    x_actor_id: str = Header(..., alias="X-Actor-ID"),
    x_actor_role: str = Header(..., alias="X-Actor-Role"),
):
    require_role(x_actor_role, {"supervisor"})

    complaint_ids = list_escalated_complaint_ids()

    log_event(
        "workflow.supervisor_dashboard_loaded",
        actor_id=x_actor_id,
        actor_role=x_actor_role,
        complaint_count=len(complaint_ids),
    )

    return {"complaint_ids": complaint_ids}
