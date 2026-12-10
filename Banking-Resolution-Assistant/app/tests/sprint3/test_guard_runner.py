import asyncio
from types import SimpleNamespace

from app.agents import guard_runner
from app.mcp_servers import storage


def test_runner_does_not_retry_failed_job_with_uncertain_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "jobs.db")

    class ComplaintTool:
        async def ainvoke(self, data):
            return [{"complaint_id": 5}] if data["after_complaint_id"] == 0 else []

    class Graph:
        calls = 0

        async def aget_state(self, config):
            return SimpleNamespace(values={}, interrupts=[])

        async def ainvoke(self, payload, config):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("Temporary failure")
            return {"__interrupt__": ["human review"]}

    graph = Graph()

    async def tools():
        return [], [], ComplaintTool()

    async def build():
        return graph

    monkeypatch.setattr(guard_runner, "get_guard_tools", tools)
    monkeypatch.setattr(guard_runner, "build_graph", build)

    async def run():
        assert await guard_runner.scan_once() == []
        assert await guard_runner.scan_once() == []
        assert await guard_runner.scan_once() == []
        assert graph.calls == 1

    asyncio.run(run())
