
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
from pydantic import BaseModel, Field

from app.agents.state import ComplaintWorkflowState
from app.agents.investigation_agent import build_investigation_agent
from app.agents.write_agent import build_write_agent
from app.observability.events import log_event
from app.observability.tracing import OpenTelemetryCallbackHandler
from app.security.approval_routing import select_review_stage


class ReviewAction(BaseModel):
    priority: Literal["verify_transaction", "review_policy"]


class PolicySelectionInput(BaseModel):
    relevant_source_ids: list[str] = Field(
        description=(
            "Source IDs of the retrieved policy documents that genuinely apply "
            "to the complaint. Only select IDs present in the evidence."
        )
    )
    relevance_reasons: dict[str, str] = Field(
        description=(
            "A short explanation for each selected source ID describing why "
            "that document is relevant to the actual complaint."
        )
    )


_REVIEW_ACTIONS = {
    "verify_transaction": (
        "First verify the disputed transaction against an authoritative source."
    ),
    "review_policy": (
        "First review which retrieved policy applies to this complaint."
    ),
}


POLICY_REVIEW_SYSTEM_PROMPT = """
You are the Investigator in a banking complaint workflow.

Your task is to inspect the supplied evidence, select only relevant
approved policy documents, and choose one investigation priority.

You have three tools:
1. inspect_evidence
2. select_relevant_policies
3. verify_transaction OR review_policy

REQUIRED TOOL ORDER

1. Call inspect_evidence first.
2. Read the complaint, customer/account facts, transaction evidence,
   and every retrieved policy document.
3. Call select_relevant_policies with only the source IDs of documents
   genuinely relevant to this complaint.
4. Provide a short, accurate reason for each selected source.
5. After selecting policies, call exactly one:
   - verify_transaction
   - review_policy

Do not skip any step.

POLICY RELEVANCE RULES

Evaluate each document individually.

Consider:
- The actual complaint allegation.
- The complaint category.
- The verified customer and account information.
- The account type and product.
- The document title.
- The section title.
- The actual retrieved excerpt.
- Any conditions or prerequisites stated in the excerpt.

A document is not relevant merely because its search result contains
similar words.

Exclude documents when their scenarios contradict verified facts.

Examples:

- If customer identity and account ownership are verified,
  exclude procedures specifically for missing customer identity.
- If the customer has a checking account, exclude mortgage-servicing
  procedures.
- If the complaint concerns a disputed account service fee,
  fee investigation and fee assessment procedures may be relevant.
- General complaint investigation procedures may also be relevant
  when they genuinely apply.
- A fee-related policy does not establish that a fee was actually charged.

IMPORTANT DISTINCTIONS

- A Policy and a Playbook are different document types.
- Preserve the source IDs exactly as retrieved.
- Do not invent policies, sections, or source IDs.
- Do not select documents based only on their titles.
- Do not select a document if its actual excerpt describes an unrelated scenario.
- Do not assume a transaction occurred merely because the customer alleges it.
- Do not assume a fee was charged.
- Do not interpret an account balance as transaction evidence.

POLICY SELECTION

Select only documents that provide meaningful guidance for this complaint.

You may select:
- Directly relevant fee-specific guidance.
- Relevant complaint investigation procedures.
- Relevant general complaint-management guidance.

Do not select:
- Missing-identity procedures when identity is verified.
- Mortgage procedures for a checking account complaint.
- Unrelated product or account procedures.
- Documents whose actual scenarios do not match the complaint.

If no retrieved document is relevant, call select_relevant_policies
with an empty list and an empty reasons dictionary.

INVESTIGATION PRIORITY

After selecting policies, choose exactly one priority:

- verify_transaction: when transaction evidence is missing,
  incomplete, or unverified.
- review_policy: when transaction verification is not the primary
  outstanding issue and policy applicability needs review.

These are advisory priorities, not conclusions.

You must not approve, reject, refund, resolve, close, or contact
a customer.

Never invent missing information.
"""


def _investigation_report(
    case: dict,
    facts: dict,
    policies: list[dict],
    action: str,
    relevance_reasons: dict[str, str],
) -> str:
    """Build a readable investigation report using selected policies only."""

    def display(value: Any) -> str:
        if value is None:
            return "Not provided"
        if isinstance(value, bool):
            return "Yes" if value else "No"
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, indent=2, default=str)
        return str(value)

    def clean_excerpt(value: Any) -> str:
        if value is None:
            return "No excerpt provided."

        text = str(value)
        text = text.replace("\\r\\n", "\n")
        text = text.replace("\\n", "\n")
        text = text.replace("\r\n", "\n")
        return text.strip()

    customer = facts.get("customer")
    account = facts.get("account")

    customer = customer if isinstance(customer, dict) else {}
    account = account if isinstance(account, dict) else {}

    history = facts["transaction_history"]
    records = history["records"]

    lines = [
        "# Investigation Report",
        "",
        "## 1. Complaint Overview",
        "",
        f"- **Complaint ID:** {display(case.get('complaint_id'))}",
        f"- **Status:** {display(case.get('status'))}",
        f"- **Priority:** {display(case.get('priority'))}",
        f"- **Category:** {display(case.get('category'))}",
        f"- **Customer allegation:** {display(case.get('description'))}",
        "",
        "## 2. Customer and Account Information",
        "",
        f"- **Source:** {display(facts.get('source'))}",
        f"- **Record verified:** {display(facts.get('verified'))}",
        f"- **Customer ID:** {display(customer.get('customer_id'))}",
        f"- **Customer name:** {display(customer.get('name'))}",
        f"- **Account ID:** {display(account.get('account_id'))}",
        f"- **Account type:** {display(account.get('account_type'))}",
        f"- **Balance:** {display(account.get('balance'))}",
        "",
        "> The account balance does not establish whether a fee was charged.",
        "",
        "## 3. Transaction Evidence",
        "",
        f"- **Availability:** {display(history.get('availability'))}",
        f"- **Source:** {display(history.get('source'))}",
        f"- **Records supplied:** {len(records)}",
        "",
    ]

    if records:
        for index, record in enumerate(records, start=1):
            lines.extend([
                f"### Supplied Record {index}",
                "",
                "```json",
                json.dumps(record, ensure_ascii=False, indent=2, default=str),
                "```",
                "",
            ])
    else:
        lines.extend([
            "> No transaction records were supplied. "
            "This does not establish that no transaction occurred.",
            "",
        ])

    lines.extend([
        "## 4. Relevant Policy References",
        "",
        "_Only documents selected as relevant to this complaint are included._",
        "",
    ])

    if not policies:
        lines.extend([
            "> No relevant policy documents could be established "
            "from the retrieved evidence.",
            "",
        ])

    for policy in policies:
        source_id = str(policy.get("source_id"))
        excerpt = clean_excerpt(policy.get("text"))
        reason = relevance_reasons.get(
            source_id,
            "Relevant guidance identified during the investigation.",
        )

        lines.extend([
            f"### {display(policy.get('source_id'))} — "
            f"{display(policy.get('title'))}",
            "",
            f"- **Section:** {display(policy.get('section'))}",
            f"- **Version:** {display(policy.get('version'))}",
            f"- **Document type:** {display(policy.get('document_type'))}",
            f"- **Relevance:** {reason}",
            "",
            "**Retrieved excerpt:**",
            "",
        ])

        for excerpt_line in excerpt.splitlines():
            if excerpt_line.strip():
                lines.append(f"> {excerpt_line.strip()}")
            else:
                lines.append(">")

        lines.append("")

    lines.extend([
        "## 5. Investigation Summary and Next Steps",
        "",
        "### Selected review priority",
        "",
        _REVIEW_ACTIONS[action],
        "",
        "### Verified information",
        "",
        "- Complaint and customer/account information were retrieved.",
        "- The available transaction-history metadata was inspected.",
        "- Policy references above were selected from approved search results.",
        "",
        "### Outstanding items",
        "",
        "- Independently verify the disputed transaction using an authoritative source.",
        "- Confirm which policy provisions apply to the actual transaction.",
        "- No fee, error, refund, or final complaint outcome has been established.",
        "",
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
        status = (
            exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError)
            else exc.status_code
        )
        return status == 429 or 500 <= status < 600
    return False


async def retry_read(operation, label: str):
    for attempt in range(3):
        try:
            return await operation()
        except (
            TransientReadError,
            TimeoutError,
            httpx.TransportError,
            httpx.HTTPStatusError,
            ResponseError,
        ) as exc:
            if not _transient(exc) or attempt == 2:
                raise

            delay = 2 ** attempt
            log_event(
                "workflow.retry",
                operation=label,
                attempt=attempt + 1,
                delay_seconds=delay,
            )
            await asyncio.sleep(delay)


class RetryModelCalls(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        return await retry_read(lambda: handler(request), "ollama")


def _parse_tool_content(content: Any) -> Any:
    if isinstance(content, str):
        return json.loads(content)

    if isinstance(content, list) and all(
        isinstance(item, dict)
        and item.get("type") == "text"
        and isinstance(item.get("text"), str)
        for item in content
    ):
        values = [json.loads(item["text"]) for item in content]

        if len(values) == 1:
            return values[0]

        return [
            value
            for item in values
            for value in (item if isinstance(item, list) else [item])
        ]

    return content


async def _call_tool(tool: Any, args: dict, *, read: bool = False) -> Any:
    async def invoke():
        if isinstance(tool, BaseTool):
            call = {
                "type": "tool_call",
                "name": tool.name,
                "id": str(uuid4()),
                "args": args,
            }
            result = await tool.ainvoke(call)
        else:
            result = await tool.ainvoke(args)

        if isinstance(result, ToolMessage):
            if result.status == "error":
                content = result.content

                if isinstance(content, list):
                    content = " ".join(
                        item.get("text", "")
                        for item in content
                        if isinstance(item, dict)
                        and isinstance(item.get("text"), str)
                    )

                if read and isinstance(content, str) and any(
                    marker in content.lower()
                    for marker in (
                        "timeouterror",
                        "timed out",
                        "connectionerror",
                        "connection refused",
                        "connection reset",
                        "deadline exceeded",
                    )
                ):
                    raise TransientReadError(
                        f"MCP read tool {tool.name} temporarily unavailable"
                    )

                raise RuntimeError(
                    f"MCP tool {tool.name} returned an error: {content}"
                )

            result = result.content

        try:
            parsed = _parse_tool_content(result)

            if (
                tool.name.endswith(
                    ("search_approved_policies", "get_guard_reviews")
                )
                and isinstance(parsed, dict)
            ):
                return [parsed]

            return parsed

        except (TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"MCP tool {tool.name} returned an invalid response"
            ) from exc

    return await retry_read(invoke, tool.name) if read else await invoke()


def _object(result: Any, tool_name: str) -> dict:
    if not isinstance(result, dict):
        raise RuntimeError(
            f"MCP tool {tool_name} returned an invalid response"
        )
    return result


class PromptChain:
    def __init__(self, model: Any, tools: dict[str, Any]):
        self.model = model
        self.tools = tools

    async def investigate(self, state: ComplaintWorkflowState):
        complaint_id = state["complaint_id"]

        case = _object(
            await _call_tool(
                self.tools["get_complaint_case"],
                {"complaint_id": complaint_id},
                read=True,
            ),
            "get_complaint_case",
        )

        if case.get("found") is not True:
            return self._stop("Complaint was not found.")

        facts = _object(
            await _call_tool(
                self.tools["get_customer_account_facts"],
                {"complaint_id": complaint_id},
                read=True,
            ),
            "get_customer_account_facts",
        )

        if facts.get("found") is not True:
            return self._stop("Customer and account facts were not found.")

        category = case.get("category")

        if category not in {
            "BILLING",
            "FRAUD",
            "SERVICE",
            "ACCOUNT_MANAGEMENT",
        }:
            return self._stop(
                "Complaint category is unavailable or invalid."
            )

        history = facts.get("transaction_history")

        if (
            not isinstance(history, dict)
            or history.get("source") != "manually_entered"
            or history.get("complete") is not False
            or history.get("verified") is not False
            or history.get("availability") not in {"unavailable", "partial"}
            or not isinstance(history.get("records"), list)
            or (
                history["availability"] == "unavailable"
            ) != (not history["records"])
        ):
            return self._stop(
                "Transaction history metadata is unavailable or invalid; "
                "restart the API and MCP servers."
            )

        # Search using the actual allegation rather than a generic category query.
        allegation = str(case.get("description") or "").strip()

        if not allegation:
            return self._stop(
                "The complaint allegation is unavailable for policy searching."
            )

        query = (
            f"{category} complaint: {allegation}. "
            "Find relevant investigation procedures, disputed fee guidance, "
            "transaction verification, fee assessment, and resolution procedures."
        )

        log_event(
            "agent.investigator.policy_search_started",
            complaint_id=complaint_id,
        )

        policies = await _call_tool(
            self.tools["search_approved_policies"],
            {"query": query, "top_k": 5},
            read=True,
        )

        if not isinstance(policies, list) or not policies:
            return self._stop(
                "No approved policy evidence was found."
            )

        if not all(
            isinstance(item, dict) and item.get("source_id")
            for item in policies
        ):
            return self._stop(
                "Policy evidence is missing source identifiers."
            )

        evidence = {
            "complaint": case,
            "customer_account": facts,
            "policies": policies,
        }

        log_event(
            "agent.investigator.ollama_started",
            complaint_id=complaint_id,
        )

        selected_policies: list[dict] = []
        relevance_reasons: dict[str, str] = {}
        inspected = False
        policies_selected = False
        selected_action: list[str] = []

        async def inspect_evidence() -> str:
            nonlocal inspected

            inspected = True

            evidence_summary = {
                "complaint": {
                    "complaint_id": case.get("complaint_id"),
                    "category": category,
                    "priority": case.get("priority"),
                    "status": case.get("status"),
                    "description": case.get("description"),
                },
                "customer": facts.get("customer"),
                "account": facts.get("account"),
                "transaction_history": history,
                "retrieved_policies": [
                    {
                        "source_id": policy.get("source_id"),
                        "title": policy.get("title"),
                        "section": policy.get("section"),
                        "text": policy.get("text"),
                        "version": policy.get("version"),
                        "status": policy.get("status"),
                        "document_type": policy.get("document_type"),
                    }
                    for policy in policies
                ],
            }

            log_event(
                "agent.investigator.evidence_inspected",
                complaint_id=complaint_id,
            )

            return json.dumps(
                evidence_summary,
                ensure_ascii=False,
                indent=2,
                default=str,
            )

        async def select_relevant_policies(
            relevant_source_ids: list[str],
            relevance_reasons: dict[str, str],
        ) -> str:
            nonlocal policies_selected, selected_policies

            if not inspected:
                raise RuntimeError(
                    "Evidence must be inspected before selecting policies."
                )

            if policies_selected:
                raise RuntimeError(
                    "Policy selection has already been completed."
                )

            available_ids = {
                str(policy.get("source_id"))
                for policy in policies
            }

            if len(relevant_source_ids) != len(set(relevant_source_ids)):
                raise RuntimeError(
                    "Duplicate policy source IDs were supplied."
                )

            unknown_ids = set(relevant_source_ids) - available_ids

            if unknown_ids:
                raise RuntimeError(
                    f"Selected source IDs were not retrieved: {sorted(unknown_ids)}"
                )

            if set(relevance_reasons.keys()) != set(relevant_source_ids):
                raise RuntimeError(
                    "Every selected policy must have exactly one relevance reason."
                )

            if any(
                not isinstance(reason, str) or not reason.strip()
                for reason in relevance_reasons.values()
            ):
                raise RuntimeError(
                    "Policy relevance reasons must be non-empty."
                )

            selected_ids = set(relevant_source_ids)

            selected_policies = [
                policy
                for policy in policies
                if str(policy.get("source_id")) in selected_ids
            ]

            # Store a reason for each selected document.
            # Multiple chunks from one source retain the same explanation.
            selected_reasons = {
                source_id: relevance_reasons[source_id].strip()
                for source_id in relevant_source_ids
            }

            # Replace the local reasons with the validated selection.
            validated_reasons.clear()
            validated_reasons.update(selected_reasons)

            policies_selected = True

            log_event(
                "agent.investigator.policies_selected",
                complaint_id=complaint_id,
                retrieved_count=len(policies),
                selected_count=len(selected_policies),
                selected_source_ids=relevant_source_ids,
            )

            return json.dumps(
                {
                    "selected_source_ids": relevant_source_ids,
                    "selected_count": len(selected_policies),
                    "relevance_reasons": selected_reasons,
                    "message": (
                        "Policy selection recorded. "
                        "Only these selected documents will appear in the report."
                    ),
                },
                ensure_ascii=False,
                indent=2,
            )

        validated_reasons: dict[str, str] = {}

        async def verify_transaction() -> str:
            if not inspected or not policies_selected:
                raise RuntimeError(
                    "Inspect evidence and select policies before choosing a priority."
                )

            if selected_action:
                raise RuntimeError(
                    "A review priority has already been selected."
                )

            selected_action.append("verify_transaction")

            return "Prioritize independent transaction verification."

        async def review_policy() -> str:
            if not inspected or not policies_selected:
                raise RuntimeError(
                    "Inspect evidence and select policies before choosing a priority."
                )

            if selected_action:
                raise RuntimeError(
                    "A review priority has already been selected."
                )

            selected_action.append("review_policy")

            return "Prioritize review of policy applicability."

        action_tools = [
            StructuredTool.from_function(
                coroutine=inspect_evidence,
                name="inspect_evidence",
                description=(
                    "Read the complaint, verified customer/account facts, "
                    "transaction evidence, and all retrieved policy excerpts. "
                    "Must be called first."
                ),
            ),
            StructuredTool.from_function(
                coroutine=select_relevant_policies,
                name="select_relevant_policies",
                description=(
                    "Select only genuinely relevant retrieved policy source IDs "
                    "and provide a reason for each. Must be called after "
                    "inspect_evidence and before selecting a review priority."
                ),
                args_schema=PolicySelectionInput,
            ),
            StructuredTool.from_function(
                coroutine=verify_transaction,
                name="verify_transaction",
                description=(
                    "Prioritize independently verifying the disputed transaction. "
                    "Call only after inspecting evidence and selecting policies."
                ),
                return_direct=True,
            ),
            StructuredTool.from_function(
                coroutine=review_policy,
                name="review_policy",
                description=(
                    "Prioritize determining which policy applies. "
                    "Call only after inspecting evidence and selecting policies."
                ),
                return_direct=True,
            ),
        ]

        agent = build_investigation_agent(
            self.model,
            action_tools,
            system_prompt=POLICY_REVIEW_SYSTEM_PROMPT,
            model_middleware=[RetryModelCalls()],
        )

        await agent.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            "Inspect the evidence, select only relevant policy "
                            "documents with reasons, and choose one review priority."
                        ),
                    }
                ]
            },
            config={
                "callbacks": [OpenTelemetryCallbackHandler()],
            },
        )

        if not inspected:
            raise RuntimeError(
                "Investigator did not inspect the evidence."
            )

        if not policies_selected:
            raise RuntimeError(
                "Investigator did not complete policy relevance selection."
            )

        if len(selected_action) != 1:
            raise RuntimeError(
                "Investigator did not select exactly one review priority."
            )

        action = ReviewAction(priority=selected_action[0])

        if not selected_policies:
            return self._stop(
                "No relevant policy documents could be established "
                "from the retrieved evidence. Manual policy review is required."
            )

        log_event(
            "agent.investigator.priority_selected",
            complaint_id=complaint_id,
            priority=action.priority,
        )

        investigation = _investigation_report(
            case,
            facts,
            selected_policies,
            action.priority,
            validated_reasons,
        )

        log_event(
            "agent.investigator.completed",
            complaint_id=complaint_id,
        )

        return {
            "investigation": investigation,
            "collected_evidence": evidence,
            "review_action": action.priority,
            "selected_policy_source_ids": list(validated_reasons.keys()),
            "selected_policy_reasons": validated_reasons,
            "events": state.get("events", []) + [
                "investigator_completed"
            ],
        }

    @staticmethod
    def _stop(reason: str):
        return {
            "status": "ABSTAINED",
            "error": reason,
            "pending_review": None,
            "missing_information": [reason],
        }

    async def draft(self, state: ComplaintWorkflowState):
        evidence = state.get("collected_evidence")

        if not evidence:
            return self._stop(
                "Collected evidence is unavailable; start a new workflow."
            )

        if state.get("proposed_amount") is not None:
            return self._stop(
                "A proposed financial amount cannot be supported by "
                "unverified transaction evidence; manual intervention required."
            )

        action = state.get("review_action")

        if action not in _REVIEW_ACTIONS:
            return self._stop(
                "Review action is unavailable; start a new workflow."
            )

        recommendation = _evidence_only_draft(action)
        saved = None
        attempted = False

        async def create_resolution_draft() -> str:
            nonlocal saved, attempted

            if attempted:
                raise RuntimeError(
                    "Draft creation already attempted; inspect writes before retrying."
                )

            attempted = True

            log_event(
                "agent.resolver.draft_tool_started",
                complaint_id=state["complaint_id"],
            )

            saved = _object(
                await _call_tool(
                    self.tools["create_resolution_draft"],
                    {
                        "complaint_id": state["complaint_id"],
                        "recommendation": recommendation,
                        "evidence_json": evidence["policies"],
                        "proposed_amount": state.get("proposed_amount"),
                    },
                ),
                "create_resolution_draft",
            )

            return "Evidence-only draft saved."

        draft_tool = StructuredTool.from_function(
            coroutine=create_resolution_draft,
            name="create_resolution_draft",
            description="Save the predefined evidence-only review draft.",
            return_direct=True,
        )

        agent = build_write_agent(
            self.model,
            [draft_tool],
            system_prompt=(
                "Call create_resolution_draft exactly once to save the predefined "
                "evidence-only draft. Do not invent a recommendation or perform "
                "any other action."
            ),
            model_middleware=[RetryModelCalls()],
        )

        await agent.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": "Save the evidence-only review draft.",
                    }
                ]
            },
            config={
                "callbacks": [OpenTelemetryCallbackHandler()],
            },
        )

        if saved is None:
            raise RuntimeError(
                "Resolver did not save the evidence-only draft."
            )

        draft_id = saved.get("draft_id")

        if not isinstance(draft_id, str) or not draft_id:
            raise RuntimeError(
                "Draft creation was not confirmed; inspect writes before retrying."
            )

        stage = select_review_stage(state.get("proposed_amount"))

        log_event(
            "agent.resolver.completed",
            complaint_id=state["complaint_id"],
            draft_created=True,
        )

        return {
            "recommendation": recommendation,
            "draft_id": draft_id,
            "status": "draft_created",
            "guard_iteration": 0,
            "guard_findings": [],
            "guard_passed": False,
            "pending_review": None,
            "initial_review_stage": stage,
            "events": state.get("events", []) + [
                "resolver_completed"
            ],
        }

    async def guard(self, state: ComplaintWorkflowState):
        if not state.get("draft_id") or not state.get("collected_evidence"):
            return self._stop(
                "Draft or collected evidence unavailable; start a new workflow."
            )

        findings = []

        # Validate the Investigator's policy selection.
        raw_policies = state["collected_evidence"].get("policies")
        selected_ids = state.get("selected_policy_source_ids")
        selected_reasons = state.get("selected_policy_reasons")

        retrieved_ids = set()

        if not isinstance(raw_policies, list) or not raw_policies:
            findings.append(
                "Retrieved policy evidence is missing or invalid."
            )
        else:
            retrieved_ids = {
                policy.get("source_id")
                for policy in raw_policies
                if isinstance(policy, dict)
                and isinstance(policy.get("source_id"), str)
                and policy.get("source_id").strip()
            }

        valid_selected_ids = (
            isinstance(selected_ids, list)
            and len(selected_ids) > 0
            and all(
                isinstance(source_id, str) and source_id.strip()
                for source_id in selected_ids
            )
        )

        if not valid_selected_ids:
            findings.append(
                "No valid policy source IDs were selected."
            )
        else:
            if len(selected_ids) != len(set(selected_ids)):
                findings.append(
                    "Duplicate policy source IDs were selected."
                )

            invalid_ids = set(selected_ids) - retrieved_ids

            if invalid_ids:
                findings.append(
                    "Selected policy source IDs were not found "
                    "in retrieved evidence: "
                    + ", ".join(sorted(invalid_ids))
                )

        # Validate that every selected policy has a relevance reason.
        if not isinstance(selected_reasons, dict):
            findings.append(
                "Policy relevance reasons are missing or invalid."
            )
        elif valid_selected_ids:
            if set(selected_reasons.keys()) != set(selected_ids):
                findings.append(
                    "Policy relevance reasons do not match "
                    "the selected policy source IDs."
                )
            else:
                for source_id, reason in selected_reasons.items():
                    if not isinstance(reason, str) or not reason.strip():
                        findings.append(
                            f"Policy {source_id} has an empty relevance reason."
                        )

        action = state.get("review_action")

        if (
            action not in _REVIEW_ACTIONS
            or state.get("recommendation") != _evidence_only_draft(action)
        ):
            findings.append(
                "Draft is not the approved evidence-only template."
            )

        stored = _object(
            await _call_tool(
                self.tools["get_resolution_draft"],
                {"draft_id": state["draft_id"]},
                read=True,
            ),
            "get_resolution_draft",
        )

        if (
            stored.get("complaint_id") != state["complaint_id"]
            or stored.get("recommendation") != state.get("recommendation")
            or stored.get("proposed_amount") != state.get("proposed_amount")
        ):
            findings.append(
                "Saved draft does not match the review state."
            )

        if state.get("proposed_amount") is not None:
            findings.append(
                "A proposed financial amount cannot be supported "
                "by unverified transaction evidence."
            )

                # Build an auditable policy validation summary.
        policy_validation = {
            "retrieved_policy_count": (
                len(raw_policies)
                if isinstance(raw_policies, list)
                else 0
            ),
            "selected_policy_count": (
                len(selected_ids)
                if valid_selected_ids
                else 0
            ),
            "selected_policy_source_ids": (
                selected_ids if valid_selected_ids else []
            ),
            "relevance_reasons_validated": (
                isinstance(selected_reasons, dict)
                and valid_selected_ids
                and set(selected_reasons.keys()) == set(selected_ids)
                and all(
                    isinstance(reason, str) and bool(reason.strip())
                    for reason in selected_reasons.values()
                )
            ),
            "all_selected_ids_found": (
                valid_selected_ids
                and set(selected_ids).issubset(retrieved_ids)
            ),
        }

        passed = not findings
        iteration = state.get("guard_iteration", 0) + 1

        saved = _object(
            await _call_tool(
                self.tools["record_guard_review"],
                {
                    "complaint_id": state["complaint_id"],
                    "draft_id": state["draft_id"],
                    "iteration": iteration,
                    "passed": passed,
                    "findings": findings,
                },
            ),
            "record_guard_review",
        )

        if (
            saved.get("draft_id") != state["draft_id"]
            or saved.get("iteration") != iteration
        ):
            raise RuntimeError(
                "Guard review write was not confirmed; inspect writes before retrying."
            )

        log_event(
            "agent.guard.completed",
            complaint_id=state["complaint_id"],
            iteration=iteration,
            passed=passed,
        )

        if not passed:
            return {
                **self._stop(
                    "Guard review failed; manual intervention required."
                ),
                "guard_iteration": iteration,
                "guard_passed": False,
                "guard_findings": findings,
                "missing_information": findings,
                "policy_validation": policy_validation,
                "events": state.get("events", []) + [
                    f"guard_iteration_{iteration}"
                ],
            }

        return {
            "guard_iteration": iteration,
            "guard_passed": passed,
            "guard_findings": findings,
            "policy_validation": policy_validation,
            "events": state.get("events", []) + [
                f"guard_iteration_{iteration}"
            ],
        }

    async def report(self, state: ComplaintWorkflowState):
        reviews = await _call_tool(
            self.tools["get_guard_reviews"],
            {
                "complaint_id": state["complaint_id"],
                "draft_id": state["draft_id"],
            },
            read=True,
        )

        if (
            not isinstance(reviews, list)
            or not reviews
            or not isinstance(reviews[-1], dict)
            or reviews[-1].get("passed") is not True
            or reviews[-1].get("findings") != []
            or reviews[-1].get("iteration") != state.get("guard_iteration")
        ):
            return self._stop(
                "Guard review history is unavailable."
            )

        
        policy_validation = state.get("policy_validation", {})

        report = {
            "summary": (
                "Evidence-only draft passed the deterministic template, "
                "amount, and policy-selection integrity checks."
            ),
            "policy_validation": policy_validation,
            "recommendations": [
                "Verify the disputed transaction using an authoritative source.",
                "Determine applicable policy before deciding on a resolution.",
            ],
            "policy_gaps": [
                "Policy applicability has not been established."
            ],
        }

        saved = _object(
            await _call_tool(
                self.tools["save_guard_report_tool"],
                {
                    "complaint_id": state["complaint_id"],
                    "draft_id": state["draft_id"],
                    **report,
                },
            ),
            "save_guard_report_tool",
        )

        if (
            not saved.get("report_id")
            or saved.get("draft_id") != state["draft_id"]
        ):
            raise RuntimeError(
                "Guard report was not confirmed; inspect writes before retrying."
            )

        log_event(
            "agent.report_guard.completed",
            complaint_id=state["complaint_id"],
            report_id=saved["report_id"],
        )

        return {
            "report_id": saved["report_id"],
            "guard_report": {
                **report,
                "policy_validation": state.get("policy_validation", {}),
                "guard_passed": state.get("guard_passed"),
                "guard_iterations": state.get("guard_iteration"),
                "open_findings": state.get("guard_findings", []),
            },
            "events": state.get("events", []) + [
                "report_guard_completed"
            ],
        }
