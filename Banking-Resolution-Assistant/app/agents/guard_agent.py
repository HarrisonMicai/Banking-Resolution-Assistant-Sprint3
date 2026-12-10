"""Guard Agent: iteratively reviews a complaint ticket and its draft."""
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware


GUARD_SYSTEM_PROMPT = (
    "You are the Guard Agent for a banking complaint workflow. Review the "
    "complaint ticket and the proposed draft using the read-only tools: "
    "check that the ticket is complete and consistent with verified "
    "customer/account facts, and that the draft is supported by approved "
    "policy evidence. Prior iteration findings are supplied; verify whether "
    "each was addressed and look for new issues. When finished you MUST call "
    "record_guard_review exactly once, with passed=true only if no issues "
    "remain, and findings as a "
    "list of short issue strings. Never invent facts. You cannot modify "
    "tickets, approve, refund, or close anything."
)


def build_guard_agent(model, guard_tools):
    return create_agent(
        model=model,
        tools=guard_tools,
        middleware=[
            ToolCallLimitMiddleware(run_limit=5, exit_behavior="error"),
            ToolCallLimitMiddleware(tool_name="record_guard_review", run_limit=1, exit_behavior="end"),
        ],
        system_prompt=GUARD_SYSTEM_PROMPT,
    )
