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
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("websockets")

from ai_ledger import server  # noqa: E402

APP_ROOT = server.APP_ROOT
INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "smoke", "version": "0"},
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _month_range() -> tuple[str, str]:
    """The current local month as a [from, to) pair of UTC timestamps."""
    start = datetime.now().astimezone().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    to_utc = lambda moment: moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return to_utc(start), to_utc(end)


class ServerProcess:
    """A freshly started server process speaking line delimited JSON-RPC on stdio."""

    def __init__(self, data_dir, host_pid: int | None = None) -> None:
        self.port = _free_port()
        self.data_dir = data_dir
        env = {**os.environ, "APP_PORT": str(self.port), "AI_LEDGER_DATA_DIR": str(data_dir)}
        env.pop("PERSONA_SERVER_PID", None)
        if host_pid is not None:
            env["PERSONA_SERVER_PID"] = str(host_pid)
        self.process = subprocess.Popen(
            [sys.executable, "-m", "ai_ledger"], cwd=APP_ROOT, env=env,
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


@pytest.fixture
def running(tmp_path):
    if not server.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    process = ServerProcess(tmp_path / "data")
    try:
        process.wait_ready()
        yield process
    finally:
        if process.process.poll() is None:
            process.stop()


def _stop(*handles) -> None:
    for handle in handles:
        if handle.poll() is None:
            handle.kill()


def test_http_listens_before_the_handshake_can_be_answered(tmp_path):
    """The host registers its reverse proxy once initialize is answered, so HTTP is up by then."""
    if not server.UI_DIR.exists():
        pytest.skip("ui/ has not been built")
    process = ServerProcess(tmp_path / "data")
    try:
        # No wait for readiness: the answer to initialize is the earliest moment the host can proceed.
        ready = process.request(1, "initialize", INITIALIZE)
        assert ready["result"]["serverInfo"]["name"] == "ai-ledger"
        assert process.http("/api/bootstrap")["version"] == "0.1.0"
    finally:
        if process.process.poll() is None:
            process.stop()


def test_a_vanished_host_stops_the_process(tmp_path):
    """The host watch is the exit path for a stdio channel that never reports a break."""
    if not server.UI_DIR.exists():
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
    assert ready["result"]["serverInfo"]["name"] == "ai-ledger"
    assert "record_transaction" in ready["result"]["instructions"]
    running.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    listed = running.request(2, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in listed] == [
        "record_transaction", "update_transaction", "delete_transaction",
        "query_transactions", "get_summary", "list_categories",
    ]
    assert listed[0]["inputSchema"]["properties"]["amount"]["type"] == "number"
    assert listed[0]["inputSchema"]["properties"]["agentId"]["type"] == "string"

    async def record_while_listening() -> dict:
        import websockets

        async with websockets.connect(f"ws://127.0.0.1:{running.port}/ws") as socket:
            assert json.loads(await socket.recv()) == {"type": "init", "version": "0.1.0"}
            # The platform injects both identifiers into every Agent App call, on top of what the model filled in.
            running.request(3, "tools/call", {
                "name": "record_transaction",
                "arguments": {
                    "amount": 35, "category": "餐饮", "title": "午饭",
                    "agentId": "agent-1", "sessionId": "session-1",
                },
            })
            return json.loads(await asyncio.wait_for(socket.recv(), timeout=5))

    signal = asyncio.run(asyncio.wait_for(record_while_listening(), timeout=10))
    assert signal["reason"] == "agent"
    assert signal["change"]["action"] == "create"
    assert signal["change"]["transactionId"].endswith("000000000001")

    answered = running.request(4, "tools/call", {"name": "query_transactions", "arguments": {}})
    text = answered["result"]["content"][0]["text"]
    assert "午饭 ¥35.00 餐饮" in text and "当前时间" in text

    start, end = _month_range()
    page = running.http(f"/api/transactions?from={start}&to={end}")
    assert [item["title"] for item in page["transactions"]] == ["午饭"]
    # The entry carries the conversation that created it.
    assert (page["transactions"][0]["agentId"], page["transactions"][0]["sessionId"]) == ("agent-1", "session-1")

    removed = running.request(5, "tools/call", {"name": "delete_transaction", "arguments": {"transaction_id": "1"}})
    assert removed["result"]["content"][0]["text"].startswith("已删除 [1]")
    assert running.http(f"/api/transactions?from={start}&to={end}")["transactions"] == []

    # Every call leaves one line in the log. A write names the entry it touched.
    lines = [json.loads(line) for line in (running.data_dir / "ai-ledger.log").read_text(encoding="utf-8").splitlines()]
    calls = [{key: line[key] for key in ("tool", "outcome", "entry")} for line in lines if line["event"] == "tool_called"]
    assert calls == [
        {"tool": "record_transaction", "outcome": "completed", "entry": "1"},
        {"tool": "query_transactions", "outcome": "read", "entry": None},
        {"tool": "delete_transaction", "outcome": "completed", "entry": "1"},
    ]

    with urllib.request.urlopen(f"http://127.0.0.1:{running.port}/mobile", timeout=5) as response:
        assert b"mobile" in response.read()


def test_a_missing_port_refuses_to_start(tmp_path):
    env = {**os.environ, "AI_LEDGER_DATA_DIR": str(tmp_path)}
    env.pop("APP_PORT", None)
    result = subprocess.run(
        [sys.executable, "-m", "ai_ledger"], cwd=APP_ROOT, env=env,
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 1
    assert "APP_PORT_not_set" in result.stderr


def test_closing_stdio_stops_the_process(tmp_path):
    if not server.UI_DIR.exists():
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
