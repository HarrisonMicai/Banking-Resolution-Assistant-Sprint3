"""Report Guard Agent: turns Guard findings into recommendations."""
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware


REPORT_GUARD_SYSTEM_PROMPT = (
    "You are the Report Guard Agent. Read the Guard review history with "
    "get_guard_reviews, optionally confirm policy points with "
    "search_approved_policies, then analyze the findings. Identify "
    "recurring or unresolved issues and policy gaps, and produce concrete "
    "recommendations. You MUST call save_guard_report_tool exactly once "
    "with a short summary, a list of recommendations, and a list of policy "
    "gaps (empty if none). Your report is advisory for human reviewers; "
    "you cannot approve, change, or close any complaint."
)


def build_report_guard_agent(model, report_tools):
    return create_agent(
        model=model,
        tools=report_tools,
        middleware=[
            ToolCallLimitMiddleware(run_limit=5, exit_behavior="error"),
            ToolCallLimitMiddleware(tool_name="save_guard_report_tool", run_limit=1, exit_behavior="end"),
        ],
        system_prompt=REPORT_GUARD_SYSTEM_PROMPT,
    )
