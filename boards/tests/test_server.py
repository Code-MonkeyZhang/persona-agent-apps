"""End to end: a real server process over stdio MCP, HTTP and WebSocket."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytest.importorskip("websockets")

from boards import legacy, paths  # noqa: E402
from boards.db import Store  # noqa: E402

from support import legacy_package  # noqa: E402

APP_ROOT = paths.APP_ROOT
INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "smoke", "version": "0"},
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ServerProcess:
    """A freshly started server process speaking line delimited JSON-RPC on stdio."""

    def __init__(self, data_dir, host_pid: int | None = None) -> None:
        self.port = _free_port()
        self.data_dir = data_dir
        env = {**os.environ, "APP_PORT": str(self.port), "BOARDS_DATA_DIR": str(data_dir)}
        env.pop("PERSONA_SERVER_PID", None)
        if host_pid is not None:
            env["PERSONA_SERVER_PID"] = str(host_pid)
        self.process = subprocess.Popen(
            [sys.executable, "-m", "boards"], cwd=APP_ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )

    def send(self, message: dict) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, ident: int, method: str, params: dict | None = None) -> dict:
        self.send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        assert line, "server closed stdio before answering"
        message = json.loads(line)
        assert message["id"] == ident
        return message

    def http(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as response:
            return json.loads(response.read() or b"null")

    def wait_ready(self, timeout: float = 20) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self.http("/api/bootstrap")
                return
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.1)
        raise AssertionError("server did not start")

    def stop(self) -> None:
        """Closing stdin is how the host tears the MCP channel down."""
        assert self.process.stdin is not None
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            raise


def _stop(*handles) -> None:
    for handle in handles:
        if handle.poll() is None:
            handle.kill()


@pytest.fixture
def running(tmp_path):
    if not paths.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    data_dir = tmp_path / "data"
    store = Store(data_dir / "boards.db")
    legacy.import_package(store, legacy_package())
    store.close()
    process = ServerProcess(data_dir)
    try:
        process.wait_ready()
        yield process
    finally:
        if process.process.poll() is None:
            process.stop()


def test_http_listens_before_the_handshake_can_be_answered(tmp_path):
    """The host registers its reverse proxy once initialize is answered, so HTTP is up by then."""
    if not paths.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    process = ServerProcess(tmp_path / "data")
    try:
        # No wait for readiness: the answer to initialize is the earliest moment the host can proceed.
        ready = process.request(1, "initialize", INITIALIZE)
        assert ready["result"]["serverInfo"]["name"] == "boards"
        assert process.http("/api/bootstrap")["version"] == "0.1.0"
    finally:
        if process.process.poll() is None:
            process.stop()


def test_a_vanished_host_stops_the_process(tmp_path):
    """The host watch is the exit path for a stdio channel that never reports a break."""
    if not paths.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    host = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    process = ServerProcess(tmp_path / "data", host_pid=host.pid)
    try:
        process.wait_ready()
        process.request(1, "initialize", INITIALIZE)
        host.kill()
        host.wait()
        # The watch polls every five seconds and allows two more for uvicorn to stop.
        assert process.process.wait(timeout=20) == 0
    finally:
        _stop(process.process, host)


def test_handshake_tools_and_the_three_channels(running):
    ready = running.request(1, "initialize", INITIALIZE)
    assert ready["result"]["serverInfo"]["name"] == "boards"
    assert "board_list" in ready["result"]["instructions"]
    running.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    listed = running.request(2, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in listed] == [
        "board_list", "board_query", "board_add", "board_move", "board_update", "board_delete",
    ]
    add = listed[2]["inputSchema"]
    assert add["required"] == ["board", "title"] and add["properties"]["board"]["enum"] == ["task", "study", "input", "output"]
    assert add["properties"]["agentId"] == {"type": "string", "description": "平台自动注入，无需填写"}
    assert "agentId" not in add.get("required", [])

    async def add_while_listening() -> dict:
        import websockets

        async with websockets.connect(f"ws://127.0.0.1:{running.port}/ws") as socket:
            assert json.loads(await socket.recv()) == {"type": "init", "version": "0.1.0"}
            # The platform injects both identifiers into every Agent App call, on top of what the model filled in.
            running.request(3, "tools/call", {
                "name": "board_add",
                "arguments": {
                    "board": "input", "title": "午饭时看的一期", "type": "播客", "agentId": "agent-1", "sessionId": "session-1",
                },
            })
            return json.loads(await asyncio.wait_for(socket.recv(), timeout=5))

    signal = asyncio.run(asyncio.wait_for(add_while_listening(), timeout=10))
    assert signal == {"type": "change", "reason": "agent", "action": "create", "board": "input", "ids": ["4"]}

    answered = running.request(4, "tools/call", {"name": "board_query", "arguments": {"board": "input", "status": "存货"}})
    text = answered["result"]["content"][0]["text"]
    assert "[输入#4] 午饭时看的一期（存货，播客）" in text and "当前时间" in text

    page = running.http("/api/boards/input")
    added = next(card for card in page["cards"] if card["id"] == "4")
    assert added["code"] == "输入#4" and (added["agentId"], added["sessionId"]) == ("agent-1", "session-1")

    removed = running.request(5, "tools/call", {"name": "board_delete", "arguments": {"board": "input", "id": "输入#4"}})
    assert removed["result"]["content"][0]["text"] == "已删除 [输入#4] 午饭时看的一期。"
    assert [card["id"] for card in running.http("/api/boards/input")["cards"]] == ["2", "1", "3"]

    # Every call leaves one line in the log. A write names the cards it touched.
    lines = [json.loads(line) for line in (running.data_dir / "boards.log").read_text(encoding="utf-8").splitlines()]
    calls = [{key: line[key] for key in ("tool", "outcome", "board", "ids")} for line in lines if line["event"] == "tool_called"]
    assert calls == [
        {"tool": "board_add", "outcome": "completed", "board": "input", "ids": ["4"]},
        {"tool": "board_query", "outcome": "read", "board": None, "ids": None},
        {"tool": "board_delete", "outcome": "completed", "board": "input", "ids": ["4"]},
    ]

    with urllib.request.urlopen(f"http://127.0.0.1:{running.port}/mobile", timeout=5) as response:
        assert b"mobile" in response.read()


def test_a_missing_port_refuses_to_start(tmp_path):
    env = {**os.environ, "BOARDS_DATA_DIR": str(tmp_path)}
    env.pop("APP_PORT", None)
    result = subprocess.run(
        [sys.executable, "-m", "boards"], cwd=APP_ROOT, env=env,
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 1
    assert "APP_PORT_not_set" in result.stderr


def test_closing_stdio_stops_the_process(tmp_path):
    if not paths.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    process = ServerProcess(tmp_path / "data")
    try:
        process.wait_ready()
        process.request(1, "initialize", INITIALIZE)
    except BaseException:
        process.process.kill()
        raise
    process.stop()
    assert process.process.returncode == 0
