import asyncio
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langgraph.types import Command

from app.agents import graph as workflow
from app.agents import prompt_chain
from app.agents.model_factory import get_workflow_model
from app.mcp_servers import storage


@pytest.mark.parametrize("amount", [None, 25.0])
def test_prompt_chain_review_and_guard_gate(tmp_path, monkeypatch, amount):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "workflow.db")
    monkeypatch.setattr(workflow, "_graph", None)
    monkeypatch.setattr(workflow, "_checkpointer", None)
    monkeypatch.setattr(workflow, "_checkpoint_stack", None)
    monkeypatch.setenv("SPRINT3_CHECKPOINT_DB", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setattr(workflow, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(prompt_chain, "log_event", lambda *args, **kwargs: None)
    calls = []

    class Tool:
        def __init__(self, name):
            self.name = name
            self.args = {"draft_id": {}}

        async def ainvoke(self, data):
            calls.append((self.name, data.copy()))
            if self.name == "get_complaint_case":
                return {"found": True, "category": "BILLING",
                        "description": "Customer disputes an incorrect account fee of .00"}
            if self.name == "get_customer_account_facts":
                return {"found": True, "account": {"account_id": 1, "balance": 0.0},
                        "transaction_history": {"source": "manually_entered", "complete": False,
                                                "verified": False, "availability": "unavailable", "records": []}}
            if self.name == "search_approved_policies":
                return [{"source_id": "p1", "text": "Review fee disputes."}]
            if self.name == "create_resolution_draft":
                return storage.create_draft(
                    data["complaint_id"], data["recommendation"],
                    data["evidence_json"], data["proposed_amount"]
                )
            if self.name == "get_resolution_draft":
                return storage.get_draft(data["draft_id"])
            if self.name == "record_guard_review":
                return storage.save_guard_review(**data)
            if self.name == "get_guard_reviews":
                return storage.list_guard_reviews(**data)
            if self.name == "save_guard_report_tool":
                return storage.save_guard_report(**data)
            if self.name == "record_escalation":
                return storage.update_draft_status(data["draft_id"], "AWAITING_SUPERVISOR_REVIEW")
            if self.name == "record_human_decision":
                return storage.update_draft_status(data["draft_id"], "HUMAN_APPROVED_DRAFT")
            raise AssertionError(self.name)

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    model = Model(responses=[
        AIMessage(content="", tool_calls=[{
            "name": "inspect_evidence", "args": {}, "id": "inspect-call",
        }]),
        AIMessage(content="", tool_calls=[{
            "name": "verify_transaction", "args": {}, "id": "priority-call",
        }]),
        AIMessage(content="", tool_calls=[{
            "name": "create_resolution_draft", "args": {}, "id": "draft-call",
        }]),
    ])
    investigator = [Tool(name) for name in (
        "get_complaint_case", "get_customer_account_facts", "search_approved_policies"
    )]
    resolver = [Tool("create_resolution_draft"), Tool("get_resolution_draft")]
    decision = [Tool("record_escalation"), Tool("record_human_decision")]
    guard = [Tool("record_guard_review")]
    report = [Tool("get_guard_reviews"), Tool("save_guard_report_tool")]

    async def scoped():
        return investigator, resolver, decision

    async def guards():
        return guard, report, None

    monkeypatch.setattr(workflow, "get_scoped_tools", scoped)
    monkeypatch.setattr(workflow, "get_guard_tools", guards)
    monkeypatch.setattr(workflow, "get_workflow_model", lambda: model)

    async def run():
        graph = await workflow.build_graph()
        config = {"configurable": {"thread_id": "test-review"}}
        result = await graph.ainvoke({"complaint_id": 1, "proposed_amount": amount}, config=config)
        if amount is not None:
            assert result["status"] == "ABSTAINED"
            assert result["pending_review"] is None
            assert "proposed financial amount" in result["error"]
            assert not any(name == "create_resolution_draft" for name, _ in calls)
            await workflow.close_graph()
            return
        draft_id = result["draft_id"]
        assert storage.get_draft(draft_id)["proposed_amount"] == amount
        assert "balance does not establish whether a fee was charged" in result["recommendation"]
        assert "unverified, incomplete" in result["investigation"]
        assert "applicability has not been determined" in result["investigation"]
        assert [x["iteration"] for x in storage.list_guard_reviews(1, draft_id)] == [1]
        assert next(data["query"] for name, data in calls if name == "search_approved_policies") == "BILLING complaint handling policy"
        assert sum(name == "create_resolution_draft" for name, _ in calls) == 1
        assert not any(name == "embed_resolution_draft" for name, _ in calls)
        assert result["__interrupt__"][0].value["allowed_decisions"] == ["escalate"]
        assert result["__interrupt__"][0].value["investigation"] == result["investigation"]
        assert result["guard_report"]["guard_passed"] is True
        await workflow.close_graph()
        graph = await workflow.build_graph()
        assert (await graph.aget_state(config)).values["pending_review"] == "analyst_review"
        result = await graph.ainvoke(Command(resume={
            "decision": "escalate", "reviewer_id": "analyst", "rationale": "Review"
        }), config=config)
        assert result["__interrupt__"][0].value["stage"] == "supervisor_review"
        result = await graph.ainvoke(Command(resume={
            "decision": "approve", "reviewer_id": "supervisor", "reviewer_role": "supervisor"
        }), config=config)
        assert result["status"] == "decision_recorded"
        assert storage.get_draft(draft_id)["status"] == "HUMAN_APPROVED_DRAFT"
        await workflow.close_graph()

    asyncio.run(run())


def test_exponential_backoff_only_retries_transient_reads(monkeypatch):
    delays = []
    attempts = []

    async def sleep(delay):
        delays.append(delay)

    async def transient():
        attempts.append(1)
        if len(attempts) < 3:
            raise httpx.ConnectError("unavailable")
        return "ok"

    monkeypatch.setattr(prompt_chain.asyncio, "sleep", sleep)
    monkeypatch.setattr(prompt_chain, "log_event", lambda *args, **kwargs: None)
    assert asyncio.run(prompt_chain.retry_read(transient, "test")) == "ok"
    assert len(attempts) == 3
    assert delays == [1, 2]

    attempts.clear()
    delays.clear()

    async def invalid():
        attempts.append(1)
        raise ValueError("invalid input")

    with pytest.raises(ValueError):
        asyncio.run(prompt_chain.retry_read(invalid, "test"))
    assert len(attempts) == 1
    assert not delays

    attempts.clear()

    async def unavailable():
        attempts.append(1)
        raise httpx.ConnectError("unavailable")

    with pytest.raises(httpx.ConnectError):
        asyncio.run(prompt_chain.retry_read(unavailable, "test"))
    assert len(attempts) == 3
    assert delays == [1, 2]


def test_missing_policy_evidence_stops_before_model_and_write():
    class Tool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, data):
            if self.name == "search_approved_policies":
                return []
            if self.name == "get_customer_account_facts":
                return {"found": True, "transaction_history": {
                    "source": "manually_entered", "complete": False, "verified": False,
                    "availability": "unavailable", "records": []}}
            return {"found": True, "category": "BILLING", "description": "Fee"}

    tools = {name: Tool(name) for name in (
        "get_complaint_case", "get_customer_account_facts", "search_approved_policies"
    )}
    result = asyncio.run(prompt_chain.PromptChain(None, tools).investigate({"complaint_id": 1}))
    assert result["status"] == "ABSTAINED"
    assert "policy evidence" in result["error"]
    assert result["pending_review"] is None


def test_uncertain_write_is_not_retried(monkeypatch):
    attempts = []

    class Tool:
        name = "create_resolution_draft"

        async def ainvoke(self, data):
            attempts.append(data)
            raise httpx.ConnectError("uncertain write")

    with pytest.raises(httpx.ConnectError):
        asyncio.run(prompt_chain._call_tool(Tool(), {"complaint_id": 1}))
    assert len(attempts) == 1


def test_transient_mcp_read_errors_are_retried(monkeypatch):
    from langchain_core.tools import ToolException, tool

    calls = []
    delays = []

    @tool
    def lookup() -> dict:
        """Look up a record."""
        calls.append(1)
        if len(calls) < 3:
            raise ToolException("TimeoutError: synthetic timeout")
        return {"found": True}

    async def sleep(delay):
        delays.append(delay)

    lookup.handle_tool_error = True
    monkeypatch.setattr(prompt_chain.asyncio, "sleep", sleep)
    monkeypatch.setattr(prompt_chain, "log_event", lambda *args, **kwargs: None)
    assert asyncio.run(prompt_chain._call_tool(lookup, {}, read=True)) == {"found": True}
    assert len(calls) == 3
    assert delays == [1, 2]


def test_workflow_rejects_non_ollama_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(ValueError, match="requires LLM_PROVIDER=ollama"):
        get_workflow_model()


def test_model_cannot_supply_free_form_review_action():
    with pytest.raises(ValueError):
        prompt_chain.ReviewAction(priority="Refund the customer")


@pytest.mark.parametrize("records,availability", [
    ([], "unavailable"),
    ([{"source_reference": "statement-line-1", "amount": "12.50"}], "partial"),
])
def test_investigation_report_separates_allegation_evidence_and_policy(records, availability):
    case = {"complaint_id": 2, "status": "SUBMITTED", "category": "BILLING",
            "priority": "HIGH", "description": "Disputed fee of .00"}
    facts = {"source": "operational_database", "verified": True,
             "customer": {"name": "Synthetic"}, "account": {"balance": 0.0},
             "transaction_history": {"source": "manually_entered",
                                     "availability": availability, "records": records}}
    policies = [{"source_id": "KB-1", "title": "Synthetic policy",
                 "section": "Intake", "text": "Record the complaint."}]
    report = prompt_chain._investigation_report(case, facts, policies, "verify_transaction")
    assert 'Customer\'s allegation: "Disputed fee of .00"' in report
    assert "balance does not establish whether a fee was charged" in report
    assert "Transaction evidence (unverified, incomplete)" in report
    assert f'Availability: "{availability}"' in report
    assert "applicability has not been determined" in report
    assert 'Source ID: "KB-1"' in report
    assert 'Excerpt: "Record the complaint."' in report
    if records:
        assert "statement-line-1" in report
        assert "No records supplied" not in report
    else:
        assert "does not establish that no transaction occurred" in report
    assert "No fee, error, policy applicability, refund, or outcome has been determined" in report


def test_resolver_cannot_claim_a_draft_was_saved_without_calling_the_tool():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    class Tool:
        name = "create_resolution_draft"

        async def ainvoke(self, data):
            raise AssertionError("A draft must not be written without a tool call")

    model = Model(responses=[AIMessage(content="The draft was saved.")])
    chain = prompt_chain.PromptChain(model, {"create_resolution_draft": Tool()})
    state = {
        "complaint_id": 1,
        "collected_evidence": {"policies": [{"source_id": "p1"}]},
        "review_action": "verify_transaction",
    }
    with pytest.raises(RuntimeError, match="did not save"):
        asyncio.run(chain.draft(state))


def test_resolver_does_not_retry_an_uncertain_draft_write():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    attempts = []

    class Tool:
        name = "create_resolution_draft"

        async def ainvoke(self, data):
            attempts.append(data)
            raise httpx.ConnectError("uncertain write")

    model = Model(responses=[AIMessage(content="", tool_calls=[{
        "name": "create_resolution_draft", "args": {}, "id": "draft-call",
    }])])
    state = {
        "complaint_id": 1,
        "collected_evidence": {"policies": [{"source_id": "p1"}]},
        "review_action": "verify_transaction",
    }
    with pytest.raises(httpx.ConnectError, match="uncertain write"):
        asyncio.run(prompt_chain.PromptChain(model, {"create_resolution_draft": Tool()}).draft(state))
    assert len(attempts) == 1


def test_investigator_cannot_select_priority_before_inspecting_evidence():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    class Tool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, data):
            if self.name == "get_complaint_case":
                return {"found": True, "category": "BILLING"}
            if self.name == "get_customer_account_facts":
                return {"found": True, "transaction_history": {
                    "source": "manually_entered", "complete": False, "verified": False,
                    "availability": "unavailable", "records": [],
                }}
            return [{"source_id": "p1"}]

    model = Model(responses=[AIMessage(content="", tool_calls=[{
        "name": "verify_transaction", "args": {}, "id": "priority-call",
    }])])
    tools = {name: Tool(name) for name in (
        "get_complaint_case", "get_customer_account_facts", "search_approved_policies",
    )}
    with pytest.raises(RuntimeError, match="must be inspected"):
        asyncio.run(prompt_chain.PromptChain(model, tools).investigate({"complaint_id": 1}))


def test_guard_blocks_saved_unsupported_fee_claim(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "workflow.db")
    monkeypatch.setattr(prompt_chain, "log_event", lambda *args, **kwargs: None)
    draft = storage.create_draft(1, "The zero balance proves no fee was charged; refund the customer.", [])

    class Tool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, data):
            if self.name == "get_resolution_draft":
                return storage.get_draft(data["draft_id"])
            return storage.save_guard_review(**data)

    tools = {name: Tool(name) for name in ("get_resolution_draft", "record_guard_review")}
    state = {
        "complaint_id": 1, "draft_id": draft["draft_id"], "collected_evidence": {"case": {}},
        "review_action": "verify_transaction",
        "recommendation": prompt_chain._evidence_only_draft("verify_transaction"),
    }
    result = asyncio.run(prompt_chain.PromptChain(None, tools).guard(state))
    assert result["status"] == "ABSTAINED"
    assert result["guard_findings"] == ["Saved draft does not match the review state."]
    assert storage.list_guard_reviews(1, draft["draft_id"])[0]["passed"] is False


def test_outdated_account_tool_is_not_mistaken_for_empty_history():
    class Tool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, data):
            if self.name == "get_complaint_case":
                return {"found": True, "category": "BILLING"}
            return {"found": True, "account": {"balance": 0.0}}

    tools = {name: Tool(name) for name in ("get_complaint_case", "get_customer_account_facts")}
    result = asyncio.run(prompt_chain.PromptChain(None, tools).investigate({"complaint_id": 1}))
    assert result["status"] == "ABSTAINED"
    assert "history metadata" in result["error"]


def test_prompt_chain_uses_real_mcp_tool_result_and_error(tmp_path, monkeypatch):
    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp.shared.memory import create_connected_server_and_client_session
    from app.mcp_servers import resolution_server

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "workflow.db")
    monkeypatch.setattr(resolution_server, "log_event", lambda *args, **kwargs: None)

    async def run():
        async with create_connected_server_and_client_session(resolution_server.mcp) as session:
            tools = {item.name: item for item in await load_mcp_tools(session)}
            draft = await prompt_chain._call_tool(tools["create_resolution_draft"], {
                "complaint_id": 1, "recommendation": "Test", "evidence_json": [],
                "proposed_amount": None,
            })
            assert draft["draft_id"]
            review = await prompt_chain._call_tool(tools["record_guard_review"], {
                "complaint_id": 1, "draft_id": draft["draft_id"], "iteration": 1,
                "passed": True, "findings": [],
            })
            assert review["draft_id"] == draft["draft_id"]
            reviews = await prompt_chain._call_tool(tools["get_guard_reviews"], {
                "complaint_id": 1, "draft_id": draft["draft_id"],
            }, read=True)
            assert len(reviews) == 1
            with pytest.raises(RuntimeError, match="returned an error"):
                await prompt_chain._call_tool(tools["get_guard_reviews"], {
                    "complaint_id": 99, "draft_id": draft["draft_id"],
                }, read=True)

    asyncio.run(run())


def test_reused_thread_and_non_interrupted_resume_are_rejected(monkeypatch):
    from fastapi import HTTPException
    from app.api.routes import agent_workflows

    class Graph:
        async def aget_state(self, config):
            return SimpleNamespace(values={"pending_review": "analyst_review"}, interrupts=[])

    async def build():
        return Graph()

    monkeypatch.setattr(agent_workflows, "build_graph", build)

    async def run():
        with pytest.raises(HTTPException) as start:
            await agent_workflows.start_workflow(
                agent_workflows.WorkflowStartRequest(complaint_id=1, thread_id="existing"),
                "analyst", "analyst",
            )
        assert start.value.status_code == 409
        with pytest.raises(HTTPException) as resume:
            await agent_workflows.resume_workflow(
                "existing", agent_workflows.WorkflowResumeRequest(decision="escalate"),
                "analyst", "analyst",
            )
        assert resume.value.status_code == 409

    asyncio.run(run())


def test_legacy_interrupted_draft_cannot_be_approved(monkeypatch):
    from fastapi import HTTPException
    from app.api.routes import agent_workflows

    class Graph:
        async def aget_state(self, config):
            return SimpleNamespace(
                values={"pending_review": "supervisor_review", "guard_passed": True,
                        "recommendation": "Old unsupported recommendation"},
                interrupts=[object()],
            )

    async def build():
        return Graph()

    monkeypatch.setattr(agent_workflows, "build_graph", build)

    async def run():
        with pytest.raises(HTTPException) as result:
            await agent_workflows.resume_workflow(
                "legacy", agent_workflows.WorkflowResumeRequest(decision="approve"),
                "supervisor", "supervisor",
            )
        assert result.value.status_code == 409
        assert "manual reconciliation" in result.value.detail

    asyncio.run(run())
