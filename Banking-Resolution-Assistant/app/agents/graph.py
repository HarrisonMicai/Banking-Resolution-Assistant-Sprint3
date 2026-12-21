
from __future__ import annotations

import asyncio
import os
from contextlib import AsyncExitStack
from pathlib import Path

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.mcp_client import get_guard_tools, get_scoped_tools
from app.agents.model_factory import get_workflow_model
from app.agents.prompt_chain import (
    PromptChain,
    _call_tool,
    _object,
    is_evidence_only_review,
)
from app.agents.state import ComplaintWorkflowState
from app.observability.events import log_event
from app.observability.tracing import get_tracer


_checkpointer = None
_checkpoint_stack = None
_graph = None
_compile_lock = asyncio.Lock()


async def build_graph():
    global _graph, _checkpointer, _checkpoint_stack

    if _graph is not None:
        return _graph

    investigator_tools, resolver_tools, decision_tools = await get_scoped_tools()
    guard_tools, report_tools, _ = await get_guard_tools()

    all_tools = (
        investigator_tools
        + resolver_tools
        + decision_tools
        + guard_tools
        + report_tools
    )

    names = (
        "get_complaint_case",
        "get_customer_account_facts",
        "search_approved_policies",
        "create_resolution_draft",
        "get_resolution_draft",
        "revise_resolution_draft",
        "record_guard_review",
        "get_guard_reviews",
        "save_guard_report_tool",
        "record_escalation",
        "record_human_decision",
    )

    tools = {}

    for name in names:
        matching = [
            tool
            for tool in all_tools
            if tool.name == name or tool.name.endswith("_" + name)
        ]

        if not matching:
            raise RuntimeError(f"MCP tool {name} is unavailable")

        tools[name] = matching[0]

    for name in (
        "record_guard_review",
        "get_guard_reviews",
        "save_guard_report_tool",
    ):
        if "draft_id" not in tools[name].args:
            raise RuntimeError(
                f"MCP tool {name} is outdated; restart the API and MCP servers"
            )

    chain = PromptChain(get_workflow_model(), tools)
    tracer = get_tracer()

    # --------------------------------------------------
    # TRACING HELPERS
    # --------------------------------------------------

    def trace_async(name, node):
        async def traced(state):
            with tracer.start_as_current_span(name):
                log_event(
                    "workflow.stage_started",
                    stage=name,
                    complaint_id=state.get("complaint_id"),
                )

                try:
                    result = await node(state)

                except Exception as exc:
                    log_event(
                        "workflow.stage_failed",
                        stage=name,
                        complaint_id=state.get("complaint_id"),
                        error_type=type(exc).__name__,
                    )
                    raise

                log_event(
                    "workflow.stage_completed",
                    stage=name,
                    complaint_id=state.get("complaint_id"),
                )

                return result

        return traced

    def trace_sync(name, node):
        def traced(state):
            with tracer.start_as_current_span(name):
                return node(state)

        return traced

    # --------------------------------------------------
    # INITIAL HUMAN REVIEW
    # --------------------------------------------------

    def initial_human_review(state: ComplaintWorkflowState):
        stage = state.get("initial_review_stage", "analyst_review")
        is_supervisor = stage == "supervisor_review"

        response = interrupt({
            "stage": stage,
            "message": (
                "Supervisor approval is required for this proposed amount."
                if is_supervisor
                else "Review the evidence-only draft and escalate it for supervisor review."
            ),
            "complaint_id": state["complaint_id"],
            "proposed_amount": state.get("proposed_amount"),
            "recommendation": state.get("recommendation", ""),
            "investigation": state.get("investigation", ""),
            "guard_report": state.get("guard_report", {}),
            "allowed_decisions": (
                ["approve", "reject"] if is_supervisor else ["escalate"]
            ),
        })

        return {
            "pending_review": None,
            "status": "initial_review_completed",
            (
                "supervisor_decision"
                if is_supervisor
                else "analyst_decision"
            ): response,
        }

    def prepare_human_review(state: ComplaintWorkflowState):
        return {
            "pending_review": state["initial_review_stage"],
        }

    # --------------------------------------------------
    # ANALYST ESCALATION
    # --------------------------------------------------

    async def escalate_draft(state: ComplaintWorkflowState):
        decision = state.get("analyst_decision", {})

        result = _object(
            await _call_tool(
                tools["record_escalation"],
                {
                    "complaint_id": state["complaint_id"],
                    "draft_id": state.get("draft_id", ""),
                    "reason": decision.get("rationale", ""),
                    "requested_by": decision.get("reviewer_id", ""),
                },
            ),
            "record_escalation",
        )

        if (
            result.get("draft_id") != state.get("draft_id")
            or result.get("status") != "AWAITING_SUPERVISOR_REVIEW"
        ):
            raise RuntimeError(
                "Escalation was not confirmed; inspect writes before retrying"
            )

        log_event(
            "workflow.escalated",
            complaint_id=state["complaint_id"],
        )

        return {
            "status": "awaiting_supervisor",
            "pending_review": "supervisor_review",
            "events": state.get("events", []) + ["escalation_recorded"],
            "escalation_result": str(result),
        }

    # --------------------------------------------------
    # SUPERVISOR REVIEW
    # --------------------------------------------------

    def supervisor_review(state: ComplaintWorkflowState):
        response = interrupt({
            "stage": "supervisor_review",
            "message": "Supervisor review is required for this draft.",
            "complaint_id": state["complaint_id"],
            "recommendation": state.get("recommendation", ""),
            "investigation": state.get("investigation", ""),
            "escalation": state.get("escalation_result", ""),
            "revision_count": state.get("revision_count", 0),
            "allowed_decisions": ["approve", "reject"],
        })

        return {
            "supervisor_decision": response,
            "pending_review": None,
            "status": "supervisor_reviewed",
        }

    # --------------------------------------------------
    # ANALYST REVISION CHECKPOINT
    # --------------------------------------------------

    def analyst_revision(state: ComplaintWorkflowState):
        response = interrupt({
            "stage": "analyst_revision",
            "message": (
                "The supervisor requested revisions. "
                "Update the recommendation and submit it for another review."
            ),
            "complaint_id": state["complaint_id"],
            "draft_id": state["draft_id"],
            "current_recommendation": state.get("recommendation", ""),
            "revision_rationale": state.get("rejection_rationale", ""),
            "revision_count": state.get("revision_count", 0),
            "required_fields": ["revised_recommendation"],
        })

        revised_recommendation = response.get(
            "revised_recommendation", ""
        ).strip()

        if not revised_recommendation:
            raise ValueError("A revised recommendation is required.")

        return {
            "revised_recommendation": revised_recommendation,
            "revision_notes": response.get("rationale", ""),
            "pending_review": None,
            "status": "revision_submitted",
        }

    # --------------------------------------------------
    # SAVE ANALYST REVISION AND RETURN TO SUPERVISOR
    # --------------------------------------------------

    async def save_analyst_revision(state: ComplaintWorkflowState):
        revised_recommendation = state.get(
            "revised_recommendation", ""
        ).strip()

        if not revised_recommendation:
            raise RuntimeError("No revised recommendation was provided.")

        draft_id = state.get("draft_id")

        if not draft_id:
            raise RuntimeError("No draft ID is available for revision.")

        revision_result = _object(
            await _call_tool(
                tools["revise_resolution_draft"],
                {
                    "draft_id": draft_id,
                    "recommendation": revised_recommendation,
                },
            ),
            "revise_resolution_draft",
        )

        if (
            revision_result.get("draft_id") != draft_id
            or revision_result.get("status") != "PENDING_ANALYST_REVIEW"
        ):
            raise RuntimeError(
                "Draft revision was not confirmed; inspect writes before retrying."
            )

        # Return the revised draft to the supervisor review queue.
        escalation_result = _object(
            await _call_tool(
                tools["record_escalation"],
                {
                    "complaint_id": state["complaint_id"],
                    "draft_id": draft_id,
                    "reason": (
                        "Analyst submitted a revised recommendation "
                        "following supervisor feedback."
                    ),
                    "requested_by": state.get("actor_id", "analyst-demo-001"),
                },
            ),
            "record_escalation",
        )

        if (
            escalation_result.get("draft_id") != draft_id
            or escalation_result.get("status") != "AWAITING_SUPERVISOR_REVIEW"
        ):
            raise RuntimeError(
                "Revised draft was saved but supervisor resubmission "
                "was not confirmed. Inspect writes before retrying."
            )

        revision_count = state.get("revision_count", 0) + 1

        log_event(
            "workflow.draft_revised",
            complaint_id=state["complaint_id"],
            revision_count=revision_count,
        )

        return {
            "recommendation": revised_recommendation,
            "revision_count": revision_count,
            "pending_review": "supervisor_review",
            "status": "awaiting_supervisor",
            "escalation_result": str(escalation_result),
            "events": state.get("events", []) + [
                "analyst_revision_saved",
                "revision_resubmitted",
            ],
        }

    # --------------------------------------------------
    # RECORD SUPERVISOR DECISION
    # --------------------------------------------------

    async def apply_decision(state: ComplaintWorkflowState):
        if not is_evidence_only_review(state):
            raise RuntimeError(
                "Draft requires manual reconciliation; start a new workflow"
            )

        decision = state.get("supervisor_decision") or {}
        draft_id = state.get("draft_id")

        if not draft_id:
            raise RuntimeError(
                "No resolution draft was saved; human decision cannot be recorded"
            )

        saved = _object(
            await _call_tool(
                tools["get_resolution_draft"],
                {"draft_id": draft_id},
                read=True,
            ),
            "get_resolution_draft",
        )

        if (
            saved.get("complaint_id") != state["complaint_id"]
            or saved.get("recommendation") != state.get("recommendation")
            or saved.get("proposed_amount") != state.get("proposed_amount")
        ):
            raise RuntimeError(
                "Saved draft changed after review; decision cannot be recorded"
            )

        result = _object(
            await _call_tool(
                tools["record_human_decision"],
                {
                    "complaint_id": state["complaint_id"],
                    "draft_id": draft_id,
                    "decision": decision.get("decision", ""),
                    "rationale": decision.get("rationale", ""),
                    "reviewer_id": decision.get("reviewer_id", ""),
                    "reviewer_role": decision.get("reviewer_role", ""),
                },
            ),
            "record_human_decision",
        )

        expected_status = {
            "approve": "HUMAN_APPROVED_DRAFT",
            "reject": "REVISION_REQUESTED",
        }.get(decision.get("decision"))

        if (
            not expected_status
            or result.get("draft_id") != draft_id
            or result.get("status") != expected_status
        ):
            raise RuntimeError(
                "Human decision was not confirmed; inspect writes before retrying"
            )

        log_event(
            "workflow.decision_recorded",
            complaint_id=state["complaint_id"],
            decision=decision.get("decision"),
        )

        if decision.get("decision") == "reject":
            return {
                "status": "revision_requested",
                "pending_review": "analyst_revision",
                "rejection_rationale": decision.get("rationale", ""),
                "events": state.get("events", []) + [
                    "human_decision_recorded"
                ],
            }

        return {
            "status": "decision_recorded",
            "pending_review": None,
            "decision_result": str(result),
            "events": state.get("events", []) + [
                "human_decision_recorded"
            ],
        }

    # --------------------------------------------------
    # GRAPH ROUTING
    # --------------------------------------------------

    def continue_unless_stopped(state: ComplaintWorkflowState):
        return (
            "stop"
            if state.get("status") in {"ABSTAINED", "DEGRADED"}
            else "continue"
        )

    def after_guard(state: ComplaintWorkflowState):
        if state.get("status") in {"ABSTAINED", "DEGRADED"}:
            return "stop"

        return "report" if state.get("guard_passed") else "stop"

    def after_review(state: ComplaintWorkflowState):
        return (
            "decision"
            if state.get("initial_review_stage") == "supervisor_review"
            else "escalate"
        )

    def after_supervisor_decision(state: ComplaintWorkflowState):
        if (
            state.get("supervisor_decision", {}).get("decision")
            == "reject"
        ):
            return "revise"

        return "stop"

    # --------------------------------------------------
    # BUILD GRAPH
    # --------------------------------------------------

    builder = StateGraph(ComplaintWorkflowState)

    builder.add_node(
        "investigator_agent",
        trace_async("agent.investigator", chain.investigate),
    )

    builder.add_node(
        "resolution_agent",
        trace_async("agent.resolver", chain.draft),
    )

    builder.add_node(
        "guard_agent",
        trace_async("agent.guard", chain.guard),
    )

    builder.add_node(
        "report_guard_agent",
        trace_async("agent.report_guard", chain.report),
    )

    builder.add_node(
        "prepare_human_review",
        prepare_human_review,
    )

    builder.add_node(
        "initial_human_review",
        trace_sync("human.initial_review", initial_human_review),
    )

    builder.add_node(
        "escalate_draft",
        trace_async("mcp.record_escalation", escalate_draft),
    )

    builder.add_node(
        "supervisor_review",
        trace_sync("human.supervisor_review", supervisor_review),
    )

    builder.add_node(
        "analyst_revision",
        trace_sync("human.analyst_revision", analyst_revision),
    )

    builder.add_node(
        "save_analyst_revision",
        trace_async(
            "mcp.revise_resolution_draft",
            save_analyst_revision,
        ),
    )

    builder.add_node(
        "apply_supervisor_decision",
        trace_async("mcp.record_human_decision", apply_decision),
    )

    # Initial workflow
    builder.add_edge(START, "investigator_agent")

    builder.add_conditional_edges(
        "investigator_agent",
        continue_unless_stopped,
        {
            "stop": END,
            "continue": "resolution_agent",
        },
    )

    builder.add_conditional_edges(
        "resolution_agent",
        continue_unless_stopped,
        {
            "stop": END,
            "continue": "guard_agent",
        },
    )

    builder.add_conditional_edges(
        "guard_agent",
        after_guard,
        {
            "stop": END,
            "report": "report_guard_agent",
        },
    )

    builder.add_conditional_edges(
        "report_guard_agent",
        continue_unless_stopped,
        {
            "stop": END,
            "continue": "prepare_human_review",
        },
    )

    # Initial analyst review and escalation
    builder.add_edge(
        "prepare_human_review",
        "initial_human_review",
    )

    builder.add_conditional_edges(
        "initial_human_review",
        after_review,
        {
            "decision": "apply_supervisor_decision",
            "escalate": "escalate_draft",
        },
    )

    # Supervisor review
    builder.add_edge(
        "escalate_draft",
        "supervisor_review",
    )

    builder.add_edge(
        "supervisor_review",
        "apply_supervisor_decision",
    )

    # Supervisor decision:
    # approve -> END
    # reject -> analyst revision
    builder.add_conditional_edges(
        "apply_supervisor_decision",
        after_supervisor_decision,
        {
            "revise": "analyst_revision",
            "stop": END,
        },
    )

    # Analyst revision -> save revision -> supervisor review again
    builder.add_edge(
        "analyst_revision",
        "save_analyst_revision",
    )

    builder.add_edge(
        "save_analyst_revision",
        "supervisor_review",
    )

    # --------------------------------------------------
    # COMPILE GRAPH
    # --------------------------------------------------

    async with _compile_lock:
        if _graph is not None:
            return _graph

        if _checkpointer is None:
            path = Path(
                os.getenv(
                    "SPRINT3_CHECKPOINT_DB",
                    "app/workflow_checkpoints.sqlite",
                )
            )

            path.parent.mkdir(parents=True, exist_ok=True)

            stack = AsyncExitStack()

            try:
                _checkpointer = await stack.enter_async_context(
                    AsyncSqliteSaver.from_conn_string(str(path))
                )

            except Exception:
                await stack.aclose()
                raise

            _checkpoint_stack = stack

        _graph = builder.compile(checkpointer=_checkpointer)

    return _graph


async def close_graph():
    global _graph, _checkpointer, _checkpoint_stack

    if _checkpoint_stack is not None:
        await _checkpoint_stack.aclose()

    _graph = None
    _checkpointer = None
    _checkpoint_stack = None
