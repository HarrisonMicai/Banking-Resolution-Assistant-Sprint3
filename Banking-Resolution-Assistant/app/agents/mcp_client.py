from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
from langchain_mcp_adapters.client import MultiServerMCPClient


def build_mcp_client() -> MultiServerMCPClient:
    base = os.getenv("MCP_BASE_URL", "http://127.0.0.1:8000/mcp")
    return MultiServerMCPClient({
        "operational": {
            "transport": "streamable_http",
            "url": f"{base}/operational/mcp/",
        },
        "policy": {
            "transport": "streamable_http",
            "url": f"{base}/policy/mcp/",
        },
        "resolution": {
            "transport": "streamable_http",
            "url": f"{base}/resolution/mcp/",
        },
    })


async def get_guard_tools():
    """Return (guard_tools, report_guard_tools, new_complaint_tool)."""
    tools = await build_mcp_client().get_tools()
    wanted = {
        "get_complaint_case", "get_customer_account_facts",
        "search_approved_policies", "record_guard_review",
        "get_guard_reviews", "save_guard_report_tool",
        "list_new_complaints",
    }
    by_name = {}
    for tool in tools:
        for name in wanted:
            if tool.name == name or tool.name.endswith("_" + name):
                by_name[name] = tool
    missing = wanted - set(by_name)
    if missing:
        raise RuntimeError(
            "Guard MCP tools unavailable: " + ", ".join(sorted(missing))
            + ". Restart the API server so the new tools are mounted."
        )
    guard = [by_name[n] for n in (
        "get_complaint_case", "get_customer_account_facts",
        "search_approved_policies", "record_guard_review",
    )]
    report = [by_name[n] for n in (
        "get_complaint_case", "get_guard_reviews", "search_approved_policies",
        "save_guard_report_tool",
    )]
    return guard, report, by_name["list_new_complaints"]


async def get_scoped_tools():
    client = build_mcp_client()
    tools = await client.get_tools()
    expected_names = {
        "get_complaint_case",
        "get_customer_account_facts",
        "search_approved_policies",
        "create_resolution_draft",
        "get_resolution_draft",
        "embed_resolution_draft",
        "revise_resolution_draft",
        "record_escalation",
        "record_human_decision",
    }
    by_name = {}
    for tool in tools:
        for expected in expected_names:
            if (
                tool.name == expected
                or tool.name.endswith("__" + expected)
                or tool.name.endswith("_" + expected)
            ):
                by_name[expected] = tool

    investigator_names = {
        "get_complaint_case",
        "get_customer_account_facts",
        "search_approved_policies",
    }
    resolver_names = {
        "create_resolution_draft",
        "get_resolution_draft",
        "embed_resolution_draft",
        "revise_resolution_draft",
    }
    decision_names = {"record_escalation", "record_human_decision"}

    missing = (investigator_names | resolver_names | decision_names) - set(by_name)
    if missing:
        raise RuntimeError(
            "MCP tools unavailable: " + ", ".join(sorted(missing))
            + ". Confirm all three MCP servers are mounted and reachable."
        )

    return (
        [by_name[name] for name in sorted(investigator_names)],
        [by_name[name] for name in sorted(resolver_names)],
        [by_name[name] for name in sorted(decision_names)],
    )
