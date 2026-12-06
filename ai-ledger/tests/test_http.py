"""HTTP and WebSocket behavior of the panel API."""

from functools import partial

import mcp.types as types
import pytest

from ai_ledger.agent import LedgerService, local_now, period_window
from ai_ledger.db import LedgerDB, to_iso
from ai_ledger.http_api import PanelHub, create_http_app
from ai_ledger.ids import CATEGORY_PREFIX
from ai_ledger.server import make_handlers

pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

DINING = f"{CATEGORY_PREFIX}-000000000001"


@pytest.fixture
def stack(tmp_path):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<html>desktop</html>", encoding="utf-8")
    (ui / "mobile.html").write_text("<html>mobile</html>", encoding="utf-8")
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n")
    service = LedgerService(LedgerDB(tmp_path / "ledger.db"))
    hub = PanelHub()
    app = create_http_app(service, hub, ui, icon, "0.0.0", 1)
    return app, service, hub


@pytest.fixture
def client(stack):
    with TestClient(stack[0]) as client:
        yield client


def _month():
    start, end = period_window(local_now(), "month")
    return {"from": to_iso(start), "to": to_iso(end)}


def _entry(**overrides):
    body = {"kind": "expense", "amount": "35", "categoryId": DINING, "title": "午饭"}
    body.update(overrides)
    return body


def _agent_call(client, stack, name, arguments):
    _, handle_call = make_handlers(stack[1], stack[2])
    params = types.CallToolRequestParams(name=name, arguments=arguments)
    return client.portal.call(handle_call, None, params)


def _count_broadcasts(hub) -> list[dict]:
    """Collect every message the hub sends from now on."""
    sent: list[dict] = []
    original = hub.broadcast

    async def counting(message: dict, **options) -> None:
        sent.append(message)
        await original(message, **options)

    hub.broadcast = counting
    return sent


# --- Static shell and reads --------------------------------------------------


def test_serves_both_entries_and_the_icon(client):
    assert "desktop" in client.get("/").text
    assert "mobile" in client.get("/mobile").text
    assert client.get("/icon.png").status_code == 200
    assert client.get("/assets/nope.js").status_code == 404


def test_bootstrap_returns_categories_and_no_settings(client):
    data = client.get("/api/bootstrap").json()
    assert "settings" not in data
    assert len(data["categories"]) == 37
    assert data["schemaVersion"] == 1 and data["version"] == "0.0.0"


def test_list_requires_a_range(client):
    assert client.get("/api/transactions").status_code == 400
    listed = client.get("/api/transactions", params=_month()).json()
    assert listed == {"transactions": [], "summary": {"expenseMinor": 0, "incomeMinor": 0, "balanceMinor": 0}}


# --- Panel edits -------------------------------------------------------------


def test_manual_entry_lifecycle(client):
    created = client.post("/api/transactions", json=_entry())
    assert created.status_code == 201
    item = created.json()
    assert item["source"] == "manual" and item["amountMinor"] == 3500

    listed = client.get("/api/transactions", params=_month()).json()
    assert [t["id"] for t in listed["transactions"]] == [item["id"]]
    assert listed["summary"]["expenseMinor"] == 3500

    patched = client.patch(f"/api/transactions/{item['id']}", json={"amount": 40, "note": "加蛋"})
    assert patched.status_code == 200
    assert patched.json()["amountMinor"] == 4000
    assert patched.json()["note"] == "加蛋" and patched.json()["title"] == "午饭"

    assert client.delete(f"/api/transactions/{item['id']}").json() == {"ok": True}
    assert client.delete(f"/api/transactions/{item['id']}").status_code == 400
    assert client.get("/api/transactions", params=_month()).json()["transactions"] == []


@pytest.mark.parametrize(
    "overrides, status, message",
    [
        ({"amount": "abc"}, 400, "金额格式不正确"),
        ({"amount": "0"}, 400, "金额必须大于 0"),
        ({"title": "  "}, 400, "请输入标题"),
        ({"categoryId": "unknown"}, 400, "所选分类已停用，请重新选择"),
        ({"kind": "income"}, 400, "分类与收支类型不匹配"),
        ({"occurredAt": "yesterday"}, 400, "账目时间无法识别"),
    ],
)
def test_manual_entry_validation(client, overrides, status, message):
    response = client.post("/api/transactions", json=_entry(**overrides))
    assert response.status_code == status
    assert response.json() == {"error": message}


def test_patch_keeps_fields_that_are_not_sent(client):
    item = client.post("/api/transactions", json=_entry(merchant="食堂", note="加蛋")).json()
    patched = client.patch(f"/api/transactions/{item['id']}", json={"amount": "40"}).json()
    assert patched["merchant"] == "食堂" and patched["note"] == "加蛋"
    cleared = client.patch(f"/api/transactions/{item['id']}", json={"merchant": "", "note": ""}).json()
    assert cleared["merchant"] is None and cleared["note"] is None


# --- Signals -----------------------------------------------------------------


def test_panels_hear_panel_edits_and_agent_calls(client, stack):
    with client.websocket_connect("/ws") as desktop, client.websocket_connect("/mobile/ws") as phone:
        assert desktop.receive_json() == {"type": "init", "version": "0.0.0"}
        assert phone.receive_json() == {"type": "init", "version": "0.0.0"}

        client.post("/api/transactions", json=_entry())
        assert desktop.receive_json() == {"type": "change", "reason": "transactions"}
        assert phone.receive_json() == {"type": "change", "reason": "transactions"}

        result = _agent_call(client, stack, "record_transaction", {
            "amount": "18", "category": "打车", "title": "打车", "agentId": "agent-1", "sessionId": "session-1",
        })
        assert "已记录" in result.content[0].text
        listed = client.get("/api/transactions", params=_month()).json()["transactions"]
        signal = desktop.receive_json()
        assert signal == {"type": "change", "reason": "agent", "change": {
            "action": "create", "transactionId": listed[0]["id"], "occurredAt": listed[0]["occurredAt"],
        }}
        assert phone.receive_json() == signal
        # The entry remembers which conversation created it.
        assert (listed[0]["agentId"], listed[0]["sessionId"]) == ("agent-1", "session-1")

        # Read tools and rejected writes answer the Agent without touching the panels.
        sent = _count_broadcasts(stack[2])
        assert "当前时间" in _agent_call(client, stack, "query_transactions", {}).content[0].text
        assert "结余" in _agent_call(client, stack, "get_summary", {}).content[0].text
        assert "缺少金额" in _agent_call(client, stack, "record_transaction", {"title": "打车"}).content[0].text
        assert sent == []


def test_an_unknown_tool_is_an_error_result(client, stack):
    result = _agent_call(client, stack, "nope", {})
    assert result.is_error is True


# --- Direct execution over the tools ----------------------------------------


def test_delete_runs_at_once_over_http(client, stack):
    created = _agent_call(client, stack, "record_transaction", {
        "amount": "35", "category": "餐饮", "title": "午饭",
    }).content[0].text
    code = created.split("[", 1)[1].split("]", 1)[0]
    removed = _agent_call(client, stack, "delete_transaction", {"transaction_id": code}).content[0].text
    assert removed.startswith("已删除 [1]")
    assert client.get("/api/transactions", params=_month()).json()["transactions"] == []


# --- Categories and the data section ----------------------------------------


def test_category_creation_and_toggle(client, stack):
    created = client.post("/api/categories", json={
        "kind": "expense", "name": "订阅", "aliases": "会员、续费", "colorHex": "5B68C9", "symbolName": "cable.connector",
    })
    assert created.status_code == 201
    category = created.json()
    assert category["aliases"] == ["会员", "续费"] and category["isDefault"] is False
    assert category["sortOrder"] >= 1000

    disabled = client.patch(f"/api/categories/{category['id']}", json={"isEnabled": False}).json()
    assert disabled["isEnabled"] is False and disabled["name"] == "订阅"
    renamed = client.patch(f"/api/categories/{category['id']}", json={"name": "订阅费"}).json()
    assert renamed["name"] == "订阅费" and renamed["isEnabled"] is False
    assert client.patch("/api/categories/missing", json={"isEnabled": True}).status_code == 404

    client.patch(f"/api/categories/{category['id']}", json={"isEnabled": True})
    result = _agent_call(client, stack, "record_transaction", {"amount": "15", "category": "续费", "title": "会员"})
    assert "订阅费" in result.content[0].text


def test_demo_clear_storage_and_exports(client):
    assert client.post("/api/demo").json() == {"loaded": 5, "demo": True}
    assert client.get("/api/bootstrap").json()["demo"] is True

    storage = client.get("/api/storage").json()
    assert storage["localDataBytes"] > 0

    package = client.get("/api/export/json").json()
    assert len(package["transactions"]) == 5 and package["schema_version"] == "1.0"
    assert "attachment" in client.get("/api/export/json").headers["content-disposition"]
    csv_text = client.get("/api/export/csv").text
    assert csv_text.startswith("\ufeffid,type,amount,currency,occurred_at,category,title,merchant,note,source\n")
    assert len(csv_text.strip().splitlines()) == 6

    assert client.post("/api/clear-transactions").json() == {"cleared": 5}
    assert client.post("/api/import/json", json=package).json() == {"imported": 5}
    assert client.post("/api/import/json", json=package).json() == {"imported": 0}
    assert client.post("/api/import/json", json={"content": "{not json"}).status_code == 400
    assert client.delete("/api/demo").json() == {"demo": False}


def test_demo_data_stays_apart_from_the_real_ledger(client, stack):
    real = stack[1].db
    client.post("/api/transactions", json=_entry(title="真实午饭"))
    real_ids = [item["id"] for item in real.recent(10)]

    with client.websocket_connect("/ws") as panel:
        assert panel.receive_json() == {"type": "init", "version": "0.0.0"}
        assert client.post("/api/demo").json() == {"loaded": 5, "demo": True}
        assert panel.receive_json() == {"type": "change", "reason": "dataset"}

        shown = client.get("/api/export/json").json()["transactions"]
        assert len(shown) == 5 and [item["id"] for item in shown] != real_ids
        client.post("/api/transactions", json=_entry(title="演示午饭"))
        assert client.post("/api/clear-transactions").json() == {"cleared": 6}
        # Edits made on demo data never reach the real ledger, and the panel hears each of them.
        assert [item["id"] for item in real.recent(10)] == real_ids
        assert [panel.receive_json()["reason"] for _ in range(2)] == ["transactions", "transactions"]

        # While demo data is shown, a message about the real ledger is dropped and the next one arrives.
        client.portal.call(partial(stack[2].broadcast, {"type": "change", "reason": "agent"}, real_only=True))
        client.portal.call(partial(stack[2].broadcast, {"type": "change", "reason": "transactions"}))
        assert panel.receive_json() == {"type": "change", "reason": "transactions"}

        assert client.delete("/api/demo").json() == {"demo": False}
        assert panel.receive_json() == {"type": "change", "reason": "dataset"}

    demo_path = real.path.with_name("demo.db")
    assert not any(demo_path.with_name(demo_path.name + suffix).exists() for suffix in ("", "-wal", "-shm"))
    assert client.get("/api/bootstrap").json()["demo"] is False
    assert sorted(item["id"] for item in client.get("/api/transactions", params=_month()).json()["transactions"]) == sorted(real_ids)

    with client.websocket_connect("/ws") as panel:
        panel.receive_json()
        _agent_call(client, stack, "record_transaction", {"amount": "18", "category": "打车", "title": "打车"})
        # Back on the real ledger, the panel hears the Agent again.
        assert panel.receive_json()["reason"] == "agent"
    assert len(real.recent(10)) == len(real_ids) + 1

    # Entering again always starts from a fresh demo ledger.
    assert client.post("/api/demo").json() == {"loaded": 5, "demo": True}
    assert len(client.get("/api/export/json").json()["transactions"]) == 5


def test_import_accepts_a_reference_app_package(client):
    package = {
        "schema_version": "1.0", "exported_at": "2026-01-01T00:00:00Z",
        "categories": [{"id": "c1", "kind": "expense", "name": "旧分类", "symbolName": "tag.fill", "colorHex": "F4A51C",
                        "isDefault": False, "isEnabled": True, "sortOrder": 1200, "aliases": []}],
        "transactions": [{"id": "t1", "kind": "expense", "amountMinor": 100, "currencyCode": "CNY",
                          "occurredAt": "2026-01-02T04:00:00Z", "categoryID": "c1", "title": "旧账", "merchant": None,
                          "note": None, "source": "manual", "originalInput": None, "aiConfidence": None,
                          "clientRequestID": None, "createdAt": "2026-01-02T04:00:01Z", "updatedAt": "2026-01-02T04:00:01Z"}],
    }
    assert client.post("/api/import/json", json=package).json() == {"imported": 1}
    bootstrap = client.get("/api/bootstrap").json()
    assert any(c["id"] == "c1" and c["name"] == "旧分类" for c in bootstrap["categories"])
    imported = client.get("/api/transactions", params={
        "from": "2026-01-01T00:00:00Z", "to": "2026-01-03T00:00:00Z",
    }).json()["transactions"]
    # The words and the confidence the reference app stored for the entry are read past.
    assert [t["id"] for t in imported] == ["t1"] and "originalInput" not in imported[0]
