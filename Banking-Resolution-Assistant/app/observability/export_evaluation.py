"""Export redacted local observability records and MCP tool metadata."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from app.mcp_servers.operational_server import mcp as operational
from app.mcp_servers.policy_server import mcp as policy
from app.mcp_servers.resolution_server import mcp as resolution


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "evaluations"
SAFE_EVENT_FIELDS = {"timestamp", "event", "trace_id", "iteration", "passed", "result_count"}
SAFE_SPAN_FIELDS = {
    "timestamp", "name", "trace_id", "span_id", "parent_span_id",
    "start_time_unix_nano", "end_time_unix_nano", "status",
}


def _records(path: Path):
    text = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    offset = 0
    while offset < len(text):
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if text.startswith("\\n", offset):
            offset += 2
            continue
        if offset == len(text):
            break
        record, offset = decoder.raw_decode(text, offset)
        if not isinstance(record, dict):
            raise ValueError(f"Expected an object in {path}")
        yield record


async def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    tools = {}
    for name, server in (("operational", operational), ("policy", policy), ("resolution", resolution)):
        tools[name] = [
            tool.model_dump(mode="json", exclude_none=True)
            for tool in await server.list_tools()
        ]
    (OUTPUT / "mcp_tool_schema.json").write_text(
        json.dumps(tools, indent=2) + "\n", encoding="utf-8"
    )
    catalogue = [
        {"server": server, "name": item["name"], "description": item.get("description", "")}
        for server, items in tools.items() for item in items
    ]
    (OUTPUT / "tools_catalogue.json").write_text(
        json.dumps(catalogue, indent=2) + "\n", encoding="utf-8"
    )
    event_path = Path(os.getenv("SPRINT3_EVENT_LOG", str(ROOT / "logs" / "sprint3_events.jsonl")))
    span_path = Path(os.getenv("SPRINT3_TRACE_LOG", str(ROOT / "logs" / "otel_spans.jsonl")))
    if not event_path.exists() or not span_path.exists():
        raise FileNotFoundError("Run the workflow to produce event and span logs before exporting traces.")
    with (OUTPUT / "logs.jsonl").open("w", encoding="utf-8") as handle:
        for record in _records(event_path):
            handle.write(json.dumps({k: v for k, v in record.items() if k in SAFE_EVENT_FIELDS}) + "\n")
    spans = [
        {k: v for k, v in record.items() if k in SAFE_SPAN_FIELDS}
        for record in _records(span_path)
    ]
    (OUTPUT / "agent_trace.json").write_text(
        json.dumps(spans, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Exported {len(catalogue)} tool schemas and {len(spans)} redacted spans to {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())
