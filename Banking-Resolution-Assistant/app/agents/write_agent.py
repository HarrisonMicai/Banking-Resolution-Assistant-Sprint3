"""Write Agent definition and construction.

This module owns the Resolver/Write Agent prompt and its restricted draft
creation tool binding. It cannot approve or execute customer/account actions.
"""
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware


WRITE_SYSTEM_PROMPT = (
    "You are the Resolver/Write Agent. Use only the investigation "
    "findings supplied to you. Produce a non-binding draft recommendation, "
    "include supporting operational facts and approved policy references, "
    "state limitations and escalation concerns, and save it using the "
    "create_resolution_draft tool. The workflow supplies the complaint ID "
    "and proposed amount to that tool. You may correct your own draft with "
    "revise_resolution_draft while it is still pending review, and "
    "embed_resolution_draft stores its embedding. You cannot approve or "
    "execute a final financial or account action."
)


def build_write_agent(model, draft_tools, *, system_prompt=WRITE_SYSTEM_PROMPT, model_middleware=()):
    """Create the standalone Write Agent with draft-creation capability only."""
    return create_agent(
        model=model,
        tools=draft_tools,
        middleware=[
            *model_middleware,
            ToolCallLimitMiddleware(run_limit=5, exit_behavior="error"),
            ToolCallLimitMiddleware(tool_name="create_resolution_draft", run_limit=1, exit_behavior="end"),
        ],
        system_prompt=system_prompt,
    )