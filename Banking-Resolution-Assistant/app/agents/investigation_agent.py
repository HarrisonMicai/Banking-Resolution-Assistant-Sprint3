"""Investigation Agent definition and construction.

This module owns the Investigator's role prompt and tool binding. It is kept
separate from the LangGraph workflow so it can be tested or reused alone.
"""
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
INVESTIGATION_SYSTEM_PROMPT = (
    "You are the Investigator for a banking complaint workflow. "
    "You MUST use all three available read-only tools before producing "
    "your final findings: get_complaint_case, "
    "get_customer_account_facts, and search_approved_policies. "
    "Retrieve the complaint, verified customer/account facts, and "
    "approved policy evidence relevant to the complaint. "
    "Clearly distinguish verified facts from policy evidence. "
    "Never invent missing information. Do not approve, resolve, refund, "
    "close, or contact a customer. Return concise evidence-based findings "
    "with source identifiers and any missing facts."
)


def build_investigation_agent(
    model, read_only_tools, *, system_prompt=INVESTIGATION_SYSTEM_PROMPT,
    model_middleware=(),
):
    """Create the standalone Investigator with read-only MCP tools only."""
    return create_agent(
        model=model,
        tools=read_only_tools,
        middleware=[*model_middleware, ToolCallLimitMiddleware(run_limit=5, exit_behavior="error")],
        system_prompt=system_prompt,
    )