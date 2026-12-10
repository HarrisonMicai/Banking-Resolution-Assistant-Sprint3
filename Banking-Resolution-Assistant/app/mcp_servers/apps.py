from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from starlette.responses import PlainTextResponse
from starlette.types import Receive, Scope, Send

from app.mcp_servers.operational_server import create_mcp_server as create_operational_server
from app.mcp_servers.policy_server import create_mcp_server as create_policy_server
from app.mcp_servers.resolution_server import create_mcp_server as create_resolution_server


_SERVERS = {
    "operational": create_operational_server,
    "policy": create_policy_server,
    "resolution": create_resolution_server,
}


class _LifespanMCPApp:
    def __init__(self, app: FastAPI, name: str):
        self.app = app
        self.name = name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        apps = getattr(self.app.state, "mcp_apps", {})
        target = apps.get(self.name)
        if target is None:
            await PlainTextResponse("MCP server is not running", status_code=503)(
                scope, receive, send
            )
            return
        await target(scope, receive, send)


def mount_mcp_servers(app: FastAPI) -> None:
    """Mount stable endpoints that delegate to the current lifespan's servers."""
    for name in _SERVERS:
        app.mount(f"/mcp/{name}", _LifespanMCPApp(app, name))


@asynccontextmanager
async def run_mcp_servers(app: FastAPI):
    """Create and run fresh, single-use MCP session managers for this lifespan."""
    if getattr(app.state, "mcp_apps", None) is not None:
        raise RuntimeError("MCP servers are already running for this application")
    app.state.mcp_apps = {}
    try:
        async with AsyncExitStack() as stack:
            for name, create_server in _SERVERS.items():
                server = create_server()
                target = server.streamable_http_app()
                await stack.enter_async_context(server.session_manager.run())
                app.state.mcp_apps[name] = target
            try:
                yield
            finally:
                app.state.mcp_apps = {}
    finally:
        del app.state.mcp_apps
