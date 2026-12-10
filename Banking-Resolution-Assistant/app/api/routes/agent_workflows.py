from __future__ import annotations

from uuid import uuid4
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.agents.graph import build_graph
from app.agents.prompt_chain import is_evidence_only_review
from app.security.permissions import require_role, validate_decision
from app.observability.events import log_event
from langgraph.types import Command

router = APIRouter(prefix="/agent", tags=["Sprint 3 Agent Workflow"])


class WorkflowStartRequest(BaseModel):
    complaint_id: int = Field(gt=0)
    proposed_amount: float | None = Field(default=None, ge=0)
    thread_id: str | None = None


class WorkflowResumeRequest(BaseModel):
    decision: str
    rationale: str = Field(default="", max_length=2000)


def _thread_config(thread_id: str):
    return {"configurable": {"thread_id": thread_id}}


def _public_result(result: dict):
    public = dict(result)
    interrupts = public.get("__interrupt__", [])
    if interrupts:
        public["__interrupt__"] = [
            {"id": getattr(item, "id", None),
             "value": getattr(item, "value", item)}
            for item in interrupts
        ]
    return public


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
        raise HTTPException(status_code=409, detail="Workflow thread already exists; use a new thread ID")
    log_event("workflow.started", thread_id=thread_id,
              complaint_id=payload.complaint_id, actor_id=x_actor_id,
              actor_role=x_actor_role)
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
    return {"thread_id": thread_id, **_public_result(result)}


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
        raise HTTPException(status_code=404, detail="Workflow thread not found")
    if not snapshot.interrupts:
        raise HTTPException(status_code=409, detail="Workflow is not awaiting human review")
    if not is_evidence_only_review(snapshot.values):
        raise HTTPException(
            status_code=409,
            detail="Legacy or changed draft requires manual reconciliation; start a new workflow",
        )

    expected = snapshot.values.get("pending_review")
    if expected == "supervisor_review":
        require_role(x_actor_role, {"supervisor"})
    elif expected == "analyst_review":
        require_role(x_actor_role, {"analyst", "supervisor"})
    else:
        raise HTTPException(status_code=409, detail="Workflow is not awaiting human review")

    decision = validate_decision(payload.decision, expected)
    resume_value = {
        "decision": decision,
        "rationale": payload.rationale,
        "reviewer_id": x_actor_id,
        "reviewer_role": x_actor_role,
    }
    log_event("workflow.review_submitted", thread_id=thread_id,
              actor_id=x_actor_id, actor_role=x_actor_role,
              review_stage=expected, decision=decision)
    result = await graph.ainvoke(
        Command(resume=resume_value),
        config=_thread_config(thread_id),
    )
    return {"thread_id": thread_id, **_public_result(result)}
