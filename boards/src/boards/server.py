"""
Boards Agent App server.

Runs two channels in one process via an anyio task group:
- stdio MCP: exposes the board tools to the Agent
- uvicorn HTTP: serves the built panel, its JSON API and a WebSocket that
  pushes change signals to every open panel

Both channels share one BoardService, so an Agent's tool call writes data
and pushes a signal to the panels within the same event loop. The app never
sends notifications back to the Agent: the boards are the source of truth
and the Agent reads them through the query tools whenever it needs an answer.
"""

from __future__ import annotations

import os
import sys

import anyio
import mcp.types as types
import uvicorn
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .db import Store
from .http_api import PanelHub, create_http_app
from .log import initialize as log_init, log
from .paths import DB_PATH, ICON_PATH, LOG_PATH, SOURCE, UI_DIR, VERSION
from .prompts import load_prompt
from .service import BoardService, ToolResult
from .tools import dispatch, touches_task, TOOLS


# --- MCP handler factories --------------------------------------------------


def make_handlers(service: BoardService, hub: PanelHub):
    """Build the tools/list and tools/call handlers over the shared service."""

    async def handle_list_tools(_ctx, _params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=TOOLS)

    async def handle_call_tool(_ctx, params) -> types.CallToolResult:
        name = params.name
        arguments = params.arguments or {}
        error = False
        try:
            # The task mirror is refreshed before it is read, so the Agent never answers from stale data.
            if touches_task(name, arguments):
                await anyio.to_thread.run_sync(service.ensure_fresh)
            # The service runs off the event loop, so reading a title from the web never stalls the panels.
            result = await anyio.to_thread.run_sync(dispatch, service, name, arguments)
        except KeyError:
            result, error = ToolResult(f"未知工具: {name}"), True
        except Exception as e:  # noqa: BLE001 - one bad call must not kill the channel
            log("ERROR", "tool_failed", tool=name, error=repr(e))
            result, error = ToolResult("工具执行失败，请稍后重试"), True
        # The log names the cards a write touched and never repeats what the user said.
        change = result.change or {}
        log("INFO", "tool_called", tool=name, outcome=result.outcome or "read",
            board=change.get("board"), ids=change.get("ids"), error=error)
        if result.change is not None:
            await hub.broadcast({"type": "change", "reason": "agent", **result.change})
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=result.text)], isError=error
        )

    return handle_list_tools, handle_call_tool


# --- Lifecycle binding -------------------------------------------------------


def _host_alive(pid: int) -> bool:
    """Confirm the host server process is still running.

    On Windows os.kill with signal zero terminates the target,
    so query the process status through the kernel API instead.
    """
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


async def run_mcp(mcp: Server, read_stream, write_stream, uv_server: uvicorn.Server) -> None:
    """Run the MCP loop and stop the HTTP server after the stdio channel closes."""
    await mcp.run(read_stream, write_stream, mcp.create_initialization_options())
    uv_server.should_exit = True


async def watch_host(uv_server: uvicorn.Server, interval: float = 5) -> None:
    """Stop the HTTP server and exit once the host server process is gone.

    The stdio channel may never surface a break, so this watch is the reliable death signal.
    After a grace period for uvicorn to stop, os._exit guarantees the process ends.
    """
    host_pid = int(os.environ.get("PERSONA_SERVER_PID", "0"))
    if host_pid == 0:
        return
    while not uv_server.should_exit and _host_alive(host_pid):
        await anyio.sleep(interval)
    if uv_server.should_exit:
        return
    log("INFO", "host_gone_stopping_http", pid=host_pid)
    uv_server.should_exit = True
    await anyio.sleep(2)
    os._exit(0)


# --- Dual-channel runner ----------------------------------------------------


async def run() -> None:
    """Read APP_PORT, then start the HTTP server and the stdio MCP loop."""
    port = int(os.environ.get("APP_PORT", "0"))
    if port == 0:
        log("ERROR", "APP_PORT_not_set")
        sys.exit(1)

    log_init(LOG_PATH)
    service = BoardService(Store(DB_PATH))
    hub = PanelHub()
    http_app = create_http_app(service, hub, UI_DIR, ICON_PATH, VERSION)

    mcp = Server(SOURCE, version=VERSION, instructions=load_prompt("instructions"))
    handle_list, handle_call = make_handlers(service, hub)
    mcp.add_request_handler("tools/list", types.PaginatedRequestParams, handle_list)
    mcp.add_request_handler("tools/call", types.CallToolRequestParams, handle_call)

    uv_config = uvicorn.Config(
        app=http_app,
        host="127.0.0.1",
        port=port,
        log_config=None,
        access_log=False,
    )
    uv_server = uvicorn.Server(uv_config)

    log("INFO", "starting_dual_channel", port=port, version=VERSION)

    async with stdio_server() as (read_stream, write_stream):
        log("INFO", "stdio_ready")

        async with anyio.create_task_group() as tg:
            tg.start_soon(watch_host, uv_server)
            tg.start_soon(uv_server.serve)
            # The host registers the reverse proxy the moment the MCP handshake
            # succeeds, so the MCP loop only starts once HTTP is listening.
            while not uv_server.started and not uv_server.should_exit:
                await anyio.sleep(0.05)
            if not uv_server.should_exit:
                log("INFO", "http_ready", port=port)
                tg.start_soon(run_mcp, mcp, read_stream, write_stream, uv_server)
