from __future__ import annotations

import asyncio
import json
from typing import Any, Literal
from uuid import uuid4

import httpx
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from ollama import ResponseError
from pydantic import BaseModel

from app.agents.state import ComplaintWorkflowState
from app.agents.investigation_agent import build_investigation_agent
from app.agents.write_agent import build_write_agent
from app.observability.events import log_event
from app.observability.tracing import OpenTelemetryCallbackHandler
from app.security.approval_routing import select_review_stage


class ReviewAction(BaseModel):
    priority: Literal["verify_transaction", "review_policy"]


_REVIEW_ACTIONS = {
    "verify_transaction": "First verify the disputed transaction against an authoritative source.",
    "review_policy": "First review which retrieved policy applies to this complaint.",
}


def _investigation_report(case: dict, facts: dict, policies: list[dict], action: str) -> str:
    def value(record: dict, key: str) -> str:
        item = record.get(key)
        return "Not provided" if item is None else json.dumps(item, ensure_ascii=False, default=str)

    customer = facts.get("customer")
    account = facts.get("account")
    customer = customer if isinstance(customer, dict) else {}
    account = account if isinstance(account, dict) else {}
    history = facts["transaction_history"]
    lines = [
        "## Investigation findings",
        "",
        "### Complaint record",
        f"- Complaint ID: {value(case, 'complaint_id')}",
        f"- Status: {value(case, 'status')}",
        f"- Priority: {value(case, 'priority')}",
        f"- Category: {value(case, 'category')}",
        f"- Customer's allegation: {value(case, 'description')}",
        "",
        "### Customer and account database record",
        f"- Source: {value(facts, 'source')}",
        f"- Record verification flag: {value(facts, 'verified')}",
        f"- Customer ID: {value(customer, 'customer_id')}",
        f"- Customer name: {value(customer, 'name')}",
        f"- Account ID: {value(account, 'account_id')}",
        f"- Account type: {value(account, 'account_type')}",
        f"- Balance: {value(account, 'balance')}",
        "- The account balance does not establish whether a fee was charged.",
        "",
        "### Transaction evidence (unverified, incomplete)",
        f"- Availability: {value(history, 'availability')}",
        f"- Source: {value(history, 'source')}",
        f"- Records supplied: {len(history['records'])}",
    ]
    if history["records"]:
        for record in history["records"]:
            lines.append(f"- Supplied record: {json.dumps(record, ensure_ascii=False, default=str)}")
    else:
        lines.append("- No records supplied; this does not establish that no transaction occurred.")
    lines.extend([
        "",
        "### Retrieved policy excerpts (applicability has not been determined)",
    ])
    for policy in policies:
        lines.extend([
            f"- Source ID: {value(policy, 'source_id')}",
            f"  Title: {value(policy, 'title')}",
            f"  Section: {value(policy, 'section')}",
            f"  Version: {value(policy, 'version')}",
            f"  Excerpt: {value(policy, 'text')}",
        ])
    lines.extend([
        "",
        "### Outstanding review",
        f"- Selected review priority: {_REVIEW_ACTIONS[action]}",
        "- Independently verify the disputed transaction using an authoritative source.",
        "- Determine which policy applies before considering a resolution.",
        "- No fee, error, policy applicability, refund, or outcome has been determined.",
    ])
    return "\n".join(lines)


def _evidence_only_draft(action: str) -> str:
    return (
        "Evidence-only review draft. No fee, error, policy applicability, refund, "
        "or outcome has been determined.\n"
        + _REVIEW_ACTIONS[action] + "\n"
        "Independently verify the disputed transaction and assess applicable policy. "
        "Manually entered transaction records are unverified and incomplete. "
        "The account balance does not establish whether a fee was charged. "
        "Human review is required before any resolution is considered."
    )


def is_evidence_only_review(state: ComplaintWorkflowState) -> bool:
    action = state.get("review_action")
    return (
        action in _REVIEW_ACTIONS
        and state.get("recommendation") == _evidence_only_draft(action)
        and state.get("proposed_amount") is None
        and state.get("guard_passed") is True
        and bool(state.get("collected_evidence"))
    )


class TransientReadError(RuntimeError):
    pass


def _transient(exc: Exception) -> bool:
    if isinstance(exc, (TransientReadError, TimeoutError, httpx.TransportError)):
        return True
    if isinstance(exc, (httpx.HTTPStatusError, ResponseError)):
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else exc.status_code
        return status == 429 or 500 <= status < 600
    return False


async def retry_read(operation, label: str):
    for attempt in range(3):
        try:
            return await operation()
        except (TransientReadError, TimeoutError, httpx.TransportError, httpx.HTTPStatusError, ResponseError) as exc:
            if not _transient(exc) or attempt == 2:
                raise
            delay = 2 ** attempt
            log_event("workflow.retry", operation=label, attempt=attempt + 1, delay_seconds=delay)
            await asyncio.sleep(delay)


class RetryModelCalls(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        return await retry_read(lambda: handler(request), "ollama")


def _parse_tool_content(content: Any) -> Any:
    if isinstance(content, str):
        return json.loads(content)
    if isinstance(content, list) and all(
        isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)
        for item in content
    ):
        values = [json.loads(item["text"]) for item in content]
        if len(values) == 1:
            return values[0]
        return [value for item in values for value in (item if isinstance(item, list) else [item])]
    return content


async def _call_tool(tool: Any, args: dict, *, read: bool = False) -> Any:
    async def invoke():
        if isinstance(tool, BaseTool):
            call = {"type": "tool_call", "name": tool.name, "id": str(uuid4()), "args": args}
            result = await tool.ainvoke(call)
        else:
            result = await tool.ainvoke(args)
        if isinstance(result, ToolMessage):
            if result.status == "error":
                content = result.content
                if isinstance(content, list):
                    content = " ".join(
                        item.get("text", "") for item in content
                        if isinstance(item, dict) and isinstance(item.get("text"), str)
                    )
                if read and isinstance(content, str) and any(
                    marker in content.lower() for marker in (
                        "timeouterror", "timed out", "connectionerror", "connection refused",
                        "connection reset", "deadline exceeded",
                    )
                ):
                    raise TransientReadError(f"MCP read tool {tool.name} temporarily unavailable")
                raise RuntimeError(f"MCP tool {tool.name} returned an error")
            result = result.content
        try:
            parsed = _parse_tool_content(result)
            if (
                tool.name.endswith(("search_approved_policies", "get_guard_reviews"))
                and isinstance(parsed, dict)
            ):
                return [parsed]
            return parsed
        except (TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"MCP tool {tool.name} returned an invalid response") from exc

    return await retry_read(invoke, tool.name) if read else await invoke()


def _object(result: Any, tool_name: str) -> dict:
    if not isinstance(result, dict):
        raise RuntimeError(f"MCP tool {tool_name} returned an invalid response")
    return result


class PromptChain:
    def __init__(self, model: Any, tools: dict[str, Any]):
        self.model = model
        self.tools = tools

    async def investigate(self, state: ComplaintWorkflowState):
        complaint_id = state["complaint_id"]
        case = _object(await _call_tool(
            self.tools["get_complaint_case"], {"complaint_id": complaint_id}, read=True
        ), "get_complaint_case")
        if case.get("found") is not True:
            return self._stop("Complaint was not found.")
        facts = _object(await _call_tool(
            self.tools["get_customer_account_facts"], {"complaint_id": complaint_id}, read=True
        ), "get_customer_account_facts")
        if facts.get("found") is not True:
            return self._stop("Customer and account facts were not found.")
        category = case.get("category")
        if category not in {"BILLING", "FRAUD", "SERVICE", "ACCOUNT_MANAGEMENT"}:
            return self._stop("Complaint category is unavailable or invalid.")
        history = facts.get("transaction_history")
        if not isinstance(history, dict) or history.get("source") != "manually_entered" or (
            history.get("complete") is not False or history.get("verified") is not False
            or history.get("availability") not in {"unavailable", "partial"}
            or not isinstance(history.get("records"), list)
            or (history["availability"] == "unavailable") != (not history["records"])
        ):
            return self._stop("Transaction history metadata is unavailable or invalid; restart the API and MCP servers.")
        query = f"{category} complaint handling policy"
        log_event("agent.investigator.policy_search_started", complaint_id=complaint_id)
        policies = await _call_tool(
            self.tools["search_approved_policies"], {"query": query, "top_k": 5}, read=True
        )
        if not isinstance(policies, list) or not policies:
            return self._stop("No approved policy evidence was found.")
        if not all(isinstance(item, dict) and item.get("source_id") for item in policies):
            return self._stop("Policy evidence is missing source identifiers.")
        evidence = {"complaint": case, "customer_account": facts, "policies": policies}
        log_event("agent.investigator.ollama_started", complaint_id=complaint_id)
        selected = []
        inspected = False

        async def inspect_evidence() -> str:
            nonlocal inspected
            inspected = True
            return json.dumps({
                "category": category, "transaction_history": history["availability"],
                "policy_count": len(policies),
            })

        async def verify_transaction() -> str:
            if not inspected:
                raise RuntimeError("Evidence summary must be inspected before selecting a priority")
            selected.append("verify_transaction")
            return "Prioritize independent transaction verification."

        async def review_policy() -> str:
            if not inspected:
                raise RuntimeError("Evidence summary must be inspected before selecting a priority")
            selected.append("review_policy")
            return "Prioritize review of policy applicability."

        action_tools = [
            StructuredTool.from_function(
                coroutine=inspect_evidence, name="inspect_evidence",
                description="Read the retrieved evidence summary before selecting a priority.",
            ),
            StructuredTool.from_function(
                coroutine=verify_transaction, name="verify_transaction",
                description="Prioritize independently verifying the disputed transaction.",
                return_direct=True,
            ),
            StructuredTool.from_function(
                coroutine=review_policy, name="review_policy",
                description="Prioritize determining which policy applies.",
                return_direct=True,
            ),
        ]
        agent = build_investigation_agent(
            self.model, action_tools,
            system_prompt=(
                "First call inspect_evidence. After receiving its result, choose exactly one "
                "review priority by calling either verify_transaction or review_policy. "
                "These are advisory tasks, not conclusions."
            ),
            model_middleware=[RetryModelCalls()],
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "Inspect the evidence and select a review priority."}]},
            config={"callbacks": [OpenTelemetryCallbackHandler()]},
        )
        if len(selected) != 1:
            raise RuntimeError("Investigator did not select exactly one review priority")
        action = ReviewAction(priority=selected[0])
        log_event("agent.investigator.priority_selected", complaint_id=complaint_id,
                  priority=action.priority)
        investigation = _investigation_report(case, facts, policies, action.priority)
        log_event("agent.investigator.completed", complaint_id=complaint_id)
        return {"investigation": investigation, "collected_evidence": evidence,
                "review_action": action.priority,
                "events": state.get("events", []) + ["investigator_completed"]}

    @staticmethod
    def _stop(reason: str):
        return {"status": "ABSTAINED", "error": reason, "pending_review": None,
                "missing_information": [reason]}

    async def draft(self, state: ComplaintWorkflowState):
        evidence = state.get("collected_evidence")
        if not evidence:
            return self._stop("Collected evidence is unavailable; start a new workflow.")
        if state.get("proposed_amount") is not None:
            return self._stop(
                "A proposed financial amount cannot be supported by unverified transaction evidence; "
                "manual intervention required."
            )
        action = state.get("review_action")
        if action not in _REVIEW_ACTIONS:
            return self._stop("Review action is unavailable; start a new workflow.")
        recommendation = _evidence_only_draft(action)
        saved = None
        attempted = False

        async def create_resolution_draft() -> str:
            nonlocal saved, attempted
            if attempted:
                raise RuntimeError("Draft creation already attempted; inspect writes before retrying")
            attempted = True
            log_event("agent.resolver.draft_tool_started", complaint_id=state["complaint_id"])
            saved = _object(await _call_tool(self.tools["create_resolution_draft"], {
                "complaint_id": state["complaint_id"], "recommendation": recommendation,
                "evidence_json": evidence["policies"], "proposed_amount": state.get("proposed_amount"),
            }), "create_resolution_draft")
            return "Evidence-only draft saved."

        draft_tool = StructuredTool.from_function(
            coroutine=create_resolution_draft, name="create_resolution_draft",
            description="Save the predefined evidence-only review draft.",
            return_direct=True,
        )
        agent = build_write_agent(
            self.model, [draft_tool],
            system_prompt=(
                "Call create_resolution_draft exactly once to save the predefined evidence-only "
                "draft. Do not invent a recommendation or perform any other action."
            ),
            model_middleware=[RetryModelCalls()],
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "Save the evidence-only review draft."}]},
            config={"callbacks": [OpenTelemetryCallbackHandler()]},
        )
        if saved is None:
            raise RuntimeError("Resolver did not save the evidence-only draft")
        draft_id = saved.get("draft_id")
        if not isinstance(draft_id, str) or not draft_id:
            raise RuntimeError("Draft creation was not confirmed; inspect writes before retrying")
        stage = select_review_stage(state.get("proposed_amount"))
        log_event("agent.resolver.completed", complaint_id=state["complaint_id"], draft_created=True)
        return {"recommendation": recommendation, "draft_id": draft_id, "status": "draft_created",
                "guard_iteration": 0, "guard_findings": [], "guard_passed": False,
                "pending_review": None, "initial_review_stage": stage,
                "events": state.get("events", []) + ["resolver_completed"]}

    async def guard(self, state: ComplaintWorkflowState):
        if not state.get("draft_id") or not state.get("collected_evidence"):
            return self._stop("Draft or collected evidence unavailable; start a new workflow.")
        findings = []
        action = state.get("review_action")
        if action not in _REVIEW_ACTIONS or state.get("recommendation") != _evidence_only_draft(action):
            findings.append("Draft is not the approved evidence-only template.")
        stored = _object(await _call_tool(self.tools["get_resolution_draft"], {
            "draft_id": state["draft_id"],
        }, read=True), "get_resolution_draft")
        if (stored.get("complaint_id") != state["complaint_id"]
                or stored.get("recommendation") != state.get("recommendation")
                or stored.get("proposed_amount") != state.get("proposed_amount")):
            findings.append("Saved draft does not match the review state.")
        if state.get("proposed_amount") is not None:
            findings.append("A proposed financial amount cannot be supported by unverified transaction evidence.")
        passed = not findings
        iteration = state.get("guard_iteration", 0) + 1
        saved = _object(await _call_tool(self.tools["record_guard_review"], {
            "complaint_id": state["complaint_id"], "draft_id": state["draft_id"],
            "iteration": iteration, "passed": passed, "findings": findings,
        }), "record_guard_review")
        if saved.get("draft_id") != state["draft_id"] or saved.get("iteration") != iteration:
            raise RuntimeError("Guard review write was not confirmed; inspect writes before retrying")
        log_event("agent.guard.completed", complaint_id=state["complaint_id"],
                  iteration=iteration, passed=passed)
        if not passed:
            return {**self._stop("Guard review failed; manual intervention required."),
                    "guard_iteration": iteration, "guard_passed": False,
                    "guard_findings": findings, "missing_information": findings,
                    "events": state.get("events", []) + [f"guard_iteration_{iteration}"]}
        return {"guard_iteration": iteration, "guard_passed": passed,
                "guard_findings": findings,
                "events": state.get("events", []) + [f"guard_iteration_{iteration}"]}

    async def report(self, state: ComplaintWorkflowState):
        reviews = await _call_tool(self.tools["get_guard_reviews"], {
            "complaint_id": state["complaint_id"], "draft_id": state["draft_id"],
        }, read=True)
        if not isinstance(reviews, list) or not reviews or not isinstance(reviews[-1], dict) or (
            reviews[-1].get("passed") is not True or reviews[-1].get("findings") != []
            or reviews[-1].get("iteration") != state.get("guard_iteration")
        ):
            return self._stop("Guard review history is unavailable.")
        report = {
            "summary": "Evidence-only draft passed the deterministic template and amount checks.",
            "recommendations": [
                "Verify the disputed transaction using an authoritative source.",
                "Determine applicable policy before deciding on a resolution.",
            ],
            "policy_gaps": ["Policy applicability has not been established."],
        }
        saved = _object(await _call_tool(self.tools["save_guard_report_tool"], {
            "complaint_id": state["complaint_id"], "draft_id": state["draft_id"],
            **report,
        }), "save_guard_report_tool")
        if not saved.get("report_id") or saved.get("draft_id") != state["draft_id"]:
            raise RuntimeError("Guard report was not confirmed; inspect writes before retrying")
        log_event("agent.report_guard.completed", complaint_id=state["complaint_id"],
                  report_id=saved["report_id"])
        return {"report_id": saved["report_id"],
                "guard_report": {**report, "guard_passed": state.get("guard_passed"),
                                 "guard_iterations": state.get("guard_iteration"),
                                 "open_findings": state.get("guard_findings", [])},
                "events": state.get("events", []) + ["report_guard_completed"]}
