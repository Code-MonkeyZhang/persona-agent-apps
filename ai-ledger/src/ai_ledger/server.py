"""
AI ledger Agent App server.

Runs two channels in one process via an anyio task group:
- stdio MCP: exposes the ledger tools to the Agent
- uvicorn HTTP: serves the built panel, its JSON API and a WebSocket that
  pushes change signals to every open panel

Both channels share one LedgerDB instance, so an Agent's tool call writes data
and pushes a signal to the panels within the same event loop. The app never
sends notifications back to the Agent: the ledger is the source of truth and
the Agent reads it through the query tools whenever it needs an answer.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import anyio
import mcp.types as types
import uvicorn
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .agent import LedgerService, ToolResult
from .db import SCHEMA_VERSION, LedgerDB, LedgerError
from .demo import DemoLedger
from .http_api import PanelHub, create_http_app
from .ids import display_id
from .log import initialize as log_init, log
from .prompts import load_prompt
from .tools import TOOLS, dispatch

APP_ROOT = Path(__file__).resolve().parent.parent.parent
UI_DIR = APP_ROOT / "ui"
ICON_PATH = APP_ROOT / "icon.png"
# Tests and local development point the data directory elsewhere so a smoke
# run never touches the real ledger.
_DATA_OVERRIDE = os.environ.get("AI_LEDGER_DATA_DIR")
DATA_DIR = Path(_DATA_OVERRIDE) if _DATA_OVERRIDE else APP_ROOT / "data"
DB_PATH = DATA_DIR / "ledger.db"
LOG_PATH = DATA_DIR / "ai-ledger.log" if _DATA_OVERRIDE else APP_ROOT / "ai-ledger.log"

SOURCE = "ai-ledger"
VERSION = "0.1.0"


# --- MCP handler factories --------------------------------------------------


def make_handlers(service: LedgerService, hub: PanelHub):
    """Build the tools/list and tools/call handlers over the shared service."""

    async def handle_list_tools(_ctx, _params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=TOOLS)

    async def handle_call_tool(_ctx, params) -> types.CallToolResult:
        name = params.name
        error = False
        try:
            result = dispatch(service, name, params.arguments)
        except KeyError:
            result, error = ToolResult(f"未知工具: {name}"), True
        except LedgerError as e:
            result = ToolResult(str(e))
        except Exception as e:  # noqa: BLE001 - one bad call must not kill the channel
            log("ERROR", "tool_failed", tool=name, error=repr(e))
            result, error = ToolResult("工具执行失败，请稍后重试"), True
        # The log names the entry a write touched and never repeats what the user said.
        entry = display_id(result.change["transactionId"]) if result.change else None
        log("INFO", "tool_called", tool=name, outcome=result.outcome or "read", entry=entry, error=error)
        if result.change is not None:
            await hub.broadcast({"type": "change", "reason": "agent", "change": result.change}, real_only=True)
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
    db = LedgerDB(DB_PATH)
    # Demo data is disposable, so a demo ledger left behind by an earlier process is removed here.
    DemoLedger(DB_PATH).discard()
    service = LedgerService(db)
    hub = PanelHub()
    http_app = create_http_app(service, hub, UI_DIR, ICON_PATH, VERSION, SCHEMA_VERSION)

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
