"""HTTP and WebSocket behavior of the panel API."""

import json
from types import SimpleNamespace

import mcp.types as types
import pytest

from boards import legacy
from boards.db import Store
from boards.http_api import PanelHub, create_http_app
from boards.server import make_handlers
from boards.service import BoardService

pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

from support import FakeGitHub, FakeTitles, canned_project, legacy_package  # noqa: E402

OWNER = {"owner": "Code-MonkeyZhang", "project": 6}


@pytest.fixture
def stack(tmp_path):
    """The app over a filled store, with the GitHub client replaced by the fake one."""
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<html>desktop</html>", encoding="utf-8")
    (ui / "mobile.html").write_text("<html>mobile</html>", encoding="utf-8")
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n")
    github = FakeGitHub(canned_project())
    titles = FakeTitles()
    store = Store(tmp_path / "boards.db")
    legacy.import_package(store, legacy_package(), {"articles_root": str(tmp_path), "study_root": str(tmp_path)})
    service = BoardService(store, client_factory=lambda token: github, title_fetcher=titles)
    hub = PanelHub()
    app = create_http_app(service, hub, ui, icon, "0.0.0")
    yield SimpleNamespace(app=app, service=service, hub=hub, github=github, titles=titles, store=store, tmp_path=tmp_path)
    store.close()


@pytest.fixture
def client(stack):
    with TestClient(stack.app) as client:
        yield client


def _agent_call(client, stack, name, arguments):
    _, handle_call = make_handlers(stack.service, stack.hub)
    params = types.CallToolRequestParams(name=name, arguments=arguments)
    return client.portal.call(handle_call, None, params)


def _count_broadcasts(hub) -> list[dict]:
    """Collect every message the hub sends from now on."""
    sent: list[dict] = []
    original = hub.broadcast

    async def counting(message: dict) -> None:
        sent.append(message)
        await original(message)

    hub.broadcast = counting
    return sent


# --- Static shell and reads --------------------------------------------------


def test_serves_both_entries_and_the_icon(client):
    assert "desktop" in client.get("/").text
    assert "mobile" in client.get("/mobile").text
    assert client.get("/icon.png").status_code == 200
    assert client.get("/assets/nope.js").status_code == 404


def test_large_answers_travel_compressed(client):
    response = client.get("/api/boards/input", headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    assert len(response.json()["cards"]) == 3


def test_bootstrap_names_the_boards_and_the_state_of_the_mirror(client):
    data = client.get("/api/bootstrap").json()
    assert data["version"] == "0.0.0"
    assert [board["key"] for board in data["boards"]] == ["task", "study", "input", "output"]
    assert data["task"] == {"configured": False, "syncedAt": None, "stale": False, **OWNER}


def test_a_board_is_listed_with_its_cards(client):
    page = client.get("/api/boards/内容输入").json()
    assert page["board"] == "input"
    assert [card["code"] for card in page["cards"] if card["status"] == "存货"] == ["输入#1", "输入#3"]
    assert page["task"]["configured"] is False
    unknown = client.get("/api/boards/消息")
    assert unknown.status_code == 400
    assert unknown.json() == {"error": "没有名为「消息」的看板，可用：task 任务、study 学习、input 内容输入、output 内容输出"}


def test_a_card_id_with_a_slash_travels_through_the_url(client):
    assert client.get("/api/boards/study/cards/react%2F12").json()["code"] == "react#S12"
    assert client.get("/api/boards/study/cards/react/12").json()["title"] == "Effects"
    assert client.get("/api/boards/study/cards/react%2F99").status_code == 404


# --- Panel edits -------------------------------------------------------------


def test_a_card_lifecycle_over_http(client):
    created = client.post("/api/boards/input/cards", json={"title": "手动加的", "type": "文章", "priority": "P1"})
    assert created.status_code == 201
    assert created.json()["code"] == "输入#4" and created.json()["source"] == "manual"
    # The new card is a P1, so it lists before the P2 cards.
    listed = client.get("/api/boards/input").json()["cards"]
    assert [card["id"] for card in listed if card["status"] == "存货"] == ["4", "1", "3"]

    patched = client.patch("/api/boards/input/cards/4", json={"status": "准备消费", "body": "看一半"})
    assert patched.json()["status"] == "准备消费" and patched.json()["body"] == "看一半"
    assert patched.json()["fields"]["type"] == "文章"

    assert client.delete("/api/boards/input/cards/4").json() == {"ok": True}
    assert client.delete("/api/boards/input/cards/4").status_code == 404
    assert client.patch("/api/boards/input/cards/4", json={"title": "x"}).status_code == 404
    assert "输入#4" not in [card["code"] for card in client.get("/api/boards/input").json()["cards"]]


def test_panel_edits_are_validated(client):
    bad = client.post("/api/boards/input/cards", json={"title": "x", "type": "杂志"})
    assert bad.status_code == 400
    assert bad.json() == {"error": "看板内容输入的形式没有「杂志」这个选项，可选：视频、播客、文章、博客、论文"}
    assert client.post("/api/boards/input/cards", json={"type": "文章"}).json() == {"error": "请输入标题"}
    mirror = "看板任务是 GitHub Project 的镜像，卡片在 GitHub 上增删"
    assert client.post("/api/boards/task/cards", json={"title": "x"}).json() == {"error": mirror}
    assert client.delete("/api/boards/task/cards/desktop%2F1").json() == {"error": mirror}
    assert client.patch("/api/boards/study/cards/react%2F12", json={"course": "javascript"}).status_code == 400
    assert client.post("/api/boards/input/move", json={"ids": ["1"], "status": "没有这个状态"}).status_code == 400


def test_a_body_that_is_not_json_is_refused(client):
    assert client.post("/api/boards/input/cards", content=b"{not json",
                       headers={"Content-Type": "application/json"}).json() == {"error": "请求内容不是有效的 JSON"}
    assert client.post("/api/boards/input/cards", content=b"[1]",
                       headers={"Content-Type": "application/json"}).json() == {"error": "请求内容不是 JSON 对象"}


def test_move_over_http(client):
    result = client.post("/api/boards/input/move", json={"ids": ["1", "3"], "status": "准备消费"}).json()
    assert [card["id"] for card in result["moved"]] == ["1", "3"]
    assert result["skipped"] == [] and result["failed"] == []
    assert client.get("/api/boards/input/cards/1").json()["status"] == "准备消费"
    assert client.post("/api/boards/input/move", json={"ids": [], "status": "准备消费"}).status_code == 400

    again = client.post("/api/boards/input/move", json={"ids": ["1"], "status": "准备消费"}).json()
    assert again == {"moved": [], "skipped": ["输入#1"], "failed": []}
    failed = client.post("/api/boards/input/move", json={"ids": ["999"], "status": "已消费"}).json()
    assert failed == {"moved": [], "skipped": [], "failed": ["没有找到 999"]}


# --- Signals -----------------------------------------------------------------


def test_panels_hear_panel_edits_and_agent_calls(client, stack):
    with client.websocket_connect("/ws") as desktop, client.websocket_connect("/mobile/ws") as phone:
        assert desktop.receive_json() == {"type": "init", "version": "0.0.0"}
        assert phone.receive_json() == {"type": "init", "version": "0.0.0"}

        client.post("/api/boards/input/cards", json={"title": "手动加的"})
        signal = {"type": "change", "reason": "panel", "board": "input", "ids": ["4"]}
        assert desktop.receive_json() == signal and phone.receive_json() == signal

        _agent_call(client, stack, "board_add", {
            "board": "input", "title": "Agent 加的", "agentId": "agent-1", "sessionId": "session-1",
        })
        signal = {"type": "change", "reason": "agent", "action": "create", "board": "input", "ids": ["5"]}
        assert desktop.receive_json() == signal and phone.receive_json() == signal
        # The entry remembers which conversation created it.
        agent_card = client.get("/api/boards/input/cards/5").json()
        assert (agent_card["agentId"], agent_card["sessionId"]) == ("agent-1", "session-1")

        # Read tools and rejected writes answer the Agent without touching the panels.
        sent = _count_broadcasts(stack.hub)
        assert "当前时间" in _agent_call(client, stack, "board_query", {}).content[0].text
        assert "四个看板" in _agent_call(client, stack, "board_list", {}).content[0].text
        rejected = _agent_call(client, stack, "board_add", {"board": "input", "title": "x", "type": "杂志"})
        assert rejected.is_error is False and rejected.content[0].text.startswith("没有加入：")
        assert sent == []


def test_an_unknown_tool_is_an_error_result(client, stack):
    result = _agent_call(client, stack, "nope", {})
    assert result.is_error is True and result.content[0].text == "未知工具: nope"


def test_a_tool_call_leaves_one_line_in_the_log(client, stack, tmp_path):
    from boards import log as log_module

    log_module.initialize(tmp_path / "boards.log")
    _agent_call(client, stack, "board_add", {"board": "output", "title": "新想法"})
    _agent_call(client, stack, "board_query", {"board": "output"})
    lines = [json.loads(line) for line in (tmp_path / "boards.log").read_text(encoding="utf-8").splitlines()]
    calls = [{key: line[key] for key in ("tool", "outcome", "board", "ids")} for line in lines if line["event"] == "tool_called"]
    assert calls == [
        {"tool": "board_add", "outcome": "completed", "board": "output", "ids": ["3"]},
        {"tool": "board_query", "outcome": "read", "board": None, "ids": None},
    ]


# --- The task mirror ---------------------------------------------------------


def test_the_task_mirror_syncs_and_writes_over_http(client, stack):
    assert client.post("/api/tasks/sync").json() == {"error": "还没有录入 GitHub Token"}
    assert client.get("/api/settings/github").json() == {"configured": False, **OWNER}
    assert client.get("/api/boards/task").json()["cards"] == []

    saved = client.put("/api/settings/github", json={"token": " ghp_test "})
    assert saved.json() == {"configured": True, "syncedAt": None, "stale": False, "login": "Code-MonkeyZhang", **OWNER}
    # The token never travels back to the panel.
    assert "ghp_test" not in client.get("/api/settings/github").text
    assert client.put("/api/settings/github", json={"token": " "}).json() == {"error": "Token 不能为空"}
    stack.github.failure = "Bad credentials"
    assert client.put("/api/settings/github", json={"token": "ghp_bad"}).json() == {"error": "Token 验证失败：Bad credentials"}
    stack.github.failure = None

    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        synced = client.post("/api/tasks/sync").json()
        assert synced == {"syncedAt": stack.service.task_state()["syncedAt"], "count": 4}
        assert panel.receive_json() == {"type": "change", "reason": "sync", "board": "task", "ids": []}
    page = client.get("/api/boards/task").json()
    assert [card["code"] for card in page["cards"]] == ["桌面#7", "桌面#154", "移动#154", "桌面#32"]

    moved = client.post("/api/boards/task/move", json={"ids": ["桌面#154"], "status": "Done"})
    assert [card["status"] for card in moved.json()["moved"]] == ["Done"]
    assert stack.github.writes == [("set", "PVTI_persona-agent_154", "f_status", "s5")]
    patched = client.patch("/api/boards/task/cards/desktop%2F32", json={"difficulty": "Hard"})
    assert patched.json()["fields"]["difficulty"] == "Hard"
    assert stack.github.writes[-1] == ("set", "PVTI_persona-agent_32", "f_difficulty", "d1")

    # A write GitHub refuses leaves the mirror as it was and names the reason.
    stack.github.failure = "连不上 GitHub"
    failed = client.patch("/api/boards/task/cards/desktop%2F32", json={"priority": "P2"})
    assert failed.status_code == 400 and failed.json() == {"error": "写回 GitHub 失败：连不上 GitHub"}
    assert client.get("/api/boards/task/cards/desktop%2F32").json()["fields"]["priority"] is None

    # A failed sync keeps the mirror and tells the panel that it is stale.
    stack.store.set_setting("task_synced_at", "2020-01-01T00:00:00.000Z")
    assert client.post("/api/tasks/sync").json() == {"error": "同步 GitHub 失败：连不上 GitHub"}
    page = client.get("/api/boards/task").json()
    assert page["task"] == {"configured": True, "syncedAt": "2020-01-01T00:00:00.000Z", "stale": True, **OWNER}
    assert len(page["cards"]) == 4
    stack.github.failure = None
    assert client.post("/api/tasks/sync").json()["count"] == 4
    assert client.get("/api/boards/task").json()["task"]["stale"] is False

    assert client.delete("/api/settings/github").json() == {"ok": True}
    assert client.get("/api/settings/github").json() == {"configured": False, **OWNER}


def test_a_task_read_through_the_tools_refreshes_a_stale_mirror(client, stack):
    stack.store.set_setting("github_token", "ghp_test")
    stack.store.set_setting("task_synced_at", "2000-01-01T00:00:00.000Z")
    listed = _agent_call(client, stack, "board_list", {}).content[0].text
    assert stack.github.fetches == 1 and "任务看板上次同步于" in listed
    # A fresh mirror is not synced again, and a read of another board never syncs.
    _agent_call(client, stack, "board_query", {"board": "input"})
    _agent_call(client, stack, "board_list", {})
    assert stack.github.fetches == 1


def test_a_stale_mirror_that_cannot_be_refreshed_still_answers(client, stack):
    stack.store.set_setting("github_token", "ghp_test")
    stack.store.set_setting("task_synced_at", "2000-01-01T00:00:00.000Z")
    stack.github.failure = "连不上 GitHub"
    listed = _agent_call(client, stack, "board_list", {}).content[0].text
    assert "上一次同步失败" in listed and stack.service.task_state()["stale"] is True


# --- Local files ---------------------------------------------------------------


def test_a_note_is_read_and_a_folder_is_opened_over_http(client, stack, monkeypatch):
    (stack.tmp_path / "收集").mkdir()
    (stack.tmp_path / "收集" / "专访.md").write_text("# 专访", encoding="utf-8")
    note = client.get("/api/boards/input/cards/2/note").json()
    assert (note["name"], note["content"]) == ("专访.md", "# 专访")
    assert client.get("/api/boards/input/cards/1/note").json() == {"error": "这张卡片没有关联本地文件"}
    assert client.get("/api/boards/input/cards/99/note").status_code == 404

    opened = []
    monkeypatch.setattr("boards.service._reveal", lambda path: opened.append(str(path)))
    material = stack.tmp_path / "framework" / "React"
    (material / "course" / "S01-welcome").mkdir(parents=True)
    (material / "ultimate-react-course" / "01-intro").mkdir(parents=True)
    handout = client.post("/api/boards/study/cards/react%2F1/open", json={"kind": "transcripts"})
    assert handout.json() == {"path": str(material / "course" / "S01-welcome")}
    code = client.post("/api/boards/study/cards/react%2F1/open", json={"kind": "code"})
    assert code.json() == {"path": str(material / "ultimate-react-course" / "01-intro")}
    assert len(opened) == 2
    missing = client.post("/api/boards/study/cards/react%2F12/open", json={"kind": "transcripts"})
    assert missing.json() == {"error": "找不到这个目录"}
    assert client.post("/api/boards/study/cards/react%2F1/open", json={"kind": "notes"}).json() == {"error": "kind 取 transcripts 或 code"}
    assert client.post("/api/boards/study/cards/react%2F99/open", json={"kind": "code"}).status_code == 404
    assert len(opened) == 2


def test_the_title_of_a_card_is_read_from_its_link_over_http(client, stack):
    stack.titles.answers["https://www.youtube.com/watch?v=2"] = "黄仁勋专访"
    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        read = client.post("/api/boards/input/cards/2/title")
        assert read.status_code == 200 and read.json()["title"] == "黄仁勋专访"
        assert panel.receive_json() == {"type": "change", "reason": "panel", "board": "input", "ids": ["2"]}
    assert client.get("/api/boards/input/cards/2").json()["title"] == "黄仁勋专访"

    # The route comes before the card itself, so an id with a slash reaches it too.
    assert client.post("/api/boards/study/cards/react%2F12/title").json() == {"error": "这张卡片没有内容地址"}
    assert client.post("/api/boards/input/cards/3/title").json() == {"error": "这张卡片没有内容地址"}
    assert client.post("/api/boards/input/cards/99/title").status_code == 404
    stack.titles.failure = "网站返回了 HTTP 403"
    refused = client.post("/api/boards/input/cards/2/title")
    assert refused.status_code == 400 and refused.json() == {"error": "没能从链接读到标题：网站返回了 HTTP 403"}


def test_an_agent_adds_a_link_alone_and_the_panels_hear_it(client, stack):
    stack.titles.answers["https://www.youtube.com/watch?v=7"] = "Agent 读到的标题"
    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        result = _agent_call(client, stack, "board_add", {"board": "input", "url": "https://www.youtube.com/watch?v=7"})
        assert result.content[0].text == "已加入 [输入#4] Agent 读到的标题，存货"
        assert panel.receive_json() == {"type": "change", "reason": "agent", "action": "create", "board": "input", "ids": ["4"]}
    # A page that names nothing sends the Agent back to the user, and nothing to the panels.
    sent = _count_broadcasts(stack.hub)
    asked = _agent_call(client, stack, "board_add", {"board": "input", "url": "https://example.com/9"})
    assert asked.content[0].text.startswith("没能从这个链接读到标题") and sent == []
    assert len(client.get("/api/boards/input").json()["cards"]) == 4


def test_a_hub_forgets_a_socket_that_has_gone(client, stack):
    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        assert len(stack.hub._clients) == 1
    client.get("/api/bootstrap")
    assert stack.hub._clients == set()


def test_broadcasts_do_not_stop_at_a_dead_socket(client, stack):
    class Dead:
        async def send_json(self, message):
            raise RuntimeError("gone")

    stack.hub._clients.add(Dead())
    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        client.post("/api/boards/output/cards", json={"title": "新想法"})
        assert panel.receive_json()["reason"] == "panel"
    assert Dead not in {type(socket) for socket in stack.hub._clients}
