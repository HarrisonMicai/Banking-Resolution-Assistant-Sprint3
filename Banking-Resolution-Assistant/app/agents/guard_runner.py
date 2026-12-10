
"""Continuously review newly inserted complaints with the Guard workflow.

Usage (API server must be running):
    python -m app.agents.guard_runner --once
    python -m app.agents.guard_runner --interval 30
"""
from __future__ import annotations

import argparse
import asyncio
import json
from app.agents.graph import build_graph, close_graph
from app.agents.mcp_client import get_guard_tools
from app.mcp_servers.storage import register_guard_job, claim_guard_job, finish_guard_job


def _rows(raw) -> list[dict]:
    """Normalize MCP tool output into a list of complaint dictionaries."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Could not parse MCP response as JSON: {raw!r}"
            ) from exc

    if isinstance(raw, dict):
        if "complaint_id" in raw:
            return [raw]

        if "text" in raw:
            return _rows(raw["text"])

        if "content" in raw:
            return _rows(raw["content"])

        if "structuredContent" in raw:
            return _rows(raw["structuredContent"])

        raise RuntimeError("Unexpected MCP complaint response object")

    if isinstance(raw, list):
        rows = []
        for item in raw:
            rows.extend(_rows(item))
        return rows

    raise RuntimeError("Unexpected MCP complaint response type")


async def _discover_complaint_ids() -> list[int]:
    """Discover complaint pages and register pending Guard jobs."""
    _, _, list_tool = await get_guard_tools()

    after_id = 0
    ids = []
    while True:
        rows = _rows(await list_tool.ainvoke({"after_complaint_id": after_id, "limit": 100}))
        if not rows:
            break
        page_ids = [int(row["complaint_id"]) for row in rows]
        if page_ids != sorted(page_ids) or page_ids[0] <= after_id:
            raise RuntimeError("Complaint discovery returned an invalid page")
        for complaint_id in page_ids:
            register_guard_job(complaint_id)
        ids.extend(page_ids)
        after_id = page_ids[-1]
        if len(page_ids) < 100:
            break
    return ids


async def _process_complaint(graph, complaint_id: int) -> int | None:
    """Claim and process one complaint through the Guard workflow."""
    job = claim_guard_job(complaint_id)
    if job is None:
        return None

    config = {"configurable": {"thread_id": job["thread_id"]}}
    print(f"Starting complaint {complaint_id}; thread {job['thread_id']}")
    try:
        snapshot = await graph.aget_state(config)
        if snapshot.values and snapshot.interrupts:
            status = "awaiting_review"
        else:
            payload = None if snapshot.values else {"complaint_id": complaint_id}
            result = await graph.ainvoke(payload, config=config)
            if result.get("__interrupt__"):
                status = "awaiting_review"
            elif result.get("status") in {"ABSTAINED", "DEGRADED"}:
                status = "abstained"
            else:
                status = "completed"
        finish_guard_job(complaint_id, status)
        print(f"Complaint {complaint_id}: {status}; thread {job['thread_id']}")
        return complaint_id
    except Exception as exc:
        finish_guard_job(complaint_id, "failed", type(exc).__name__)
        print(f"Complaint {complaint_id}: failed ({type(exc).__name__}); reconcile any writes before retrying")
        return None


async def scan_once() -> list[int]:
    """Find new complaints and run each through the Guard workflow."""
    graph = await build_graph()
    ids = await _discover_complaint_ids()

    processed = []
    for complaint_id in ids:
        processed_id = await _process_complaint(graph, complaint_id)
        if processed_id is not None:
            processed.append(processed_id)
    return processed


async def main(once: bool, interval: int):
    try:
        while True:
            try:
                ids = await scan_once()
                print(f"Complaints processed by runner: {ids}")
            except Exception as exc:
                print(f"Guard runner error: {type(exc).__name__}: {exc}")
                if once:
                    raise
            if once:
                return
            await asyncio.sleep(interval)
    finally:
        await close_graph()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()

    if args.interval < 1:
        parser.error("--interval must be at least 1 second")

    asyncio.run(main(args.once, args.interval))
