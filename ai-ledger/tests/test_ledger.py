"""Validation, ownership and queries of the ledger service."""

import sqlite3

import pytest

from ai_ledger import backup
from ai_ledger import db as db_module
from ai_ledger.agent import LedgerService, local_now
from ai_ledger.backup import BackupError
from ai_ledger.db import LedgerDB
from ai_ledger.ids import CATEGORY_PREFIX, TRANSACTION_PREFIX
from ai_ledger.tools import TOOLS, dispatch


@pytest.fixture
def service(tmp_path) -> LedgerService:
    return LedgerService(LedgerDB(tmp_path / "ledger.db"))


def _record(service, **overrides):
    args = {"amount": "35", "category": "餐饮", "title": "午饭"}
    args.update(overrides)
    return service.record(args)


def _tables(store) -> set[str]:
    return {row["name"] for row in store._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _columns(store) -> set[str]:
    return {row["name"] for row in store._conn.execute("PRAGMA table_info(ledger_transaction)")}


def _legacy_database(path, version: int) -> None:
    """A database as it looked at the given schema version.

    It holds one entry the Agent posted, the log of the call that posted it
    and the switch that let the log keep the user's words.
    """
    stamp = "2026-01-01T00:00:00.000Z"
    legacy = sqlite3.connect(path)
    legacy.executescript(db_module._SCHEMA_V1)
    for step, statements in db_module._MIGRATIONS:
        if step > version:
            break
        for statement in statements:
            legacy.execute(statement)
    legacy.execute(f"PRAGMA user_version = {version}")
    legacy.execute(
        "INSERT INTO ledger_transaction "
        "(id, kind_raw, amount_minor, occurred_at, category_id, title, source_raw, original_input, "
        "client_request_id, created_at, updated_at) "
        "VALUES ('t1', 'expense', 3500, ?, ?, '午饭', 'agent', '午饭 35', 'c1', ?, ?)",
        (stamp, f"{CATEGORY_PREFIX}-000000000001", stamp, stamp),
    )
    legacy.execute(
        "INSERT INTO conversation_record "
        "(id, original_input, assistant_message, outcome_raw, transaction_ids, created_at, updated_at) "
        "VALUES ('c1', '午饭 35', '已录入：午饭', 'completed', '[\"t1\"]', ?, ?)",
        (stamp, stamp),
    )
    caller_columns = "agent_id, session_id, " if version >= 2 else ""
    caller_values = "'agent-2', 'session-2', " if version >= 2 else ""
    legacy.execute(
        "INSERT INTO conversation_debug_payload "
        f"(conversation_id, effective_prompt, raw_api_response, {caller_columns}created_at, updated_at) "
        f"VALUES ('c1', '{{}}', 'ok', {caller_values}?, ?)",
        (stamp, stamp),
    )
    legacy.execute("INSERT INTO settings (key, value) VALUES ('retain_original_input', '1')")
    legacy.commit()
    legacy.close()


# --- Catalog -----------------------------------------------------------------


def test_catalog_seeds_37_stable_categories(service):
    categories = service.db.categories()
    assert len(categories) == 37
    assert [c["name"] for c in categories[:3]] == ["餐饮", "购物", "日用"]
    assert categories[0]["id"] == f"{CATEGORY_PREFIX}-000000000001"
    assert categories[32]["id"] == f"{CATEGORY_PREFIX}-000000000101"
    assert sum(1 for c in categories if c["kind"] == "expense") == 32
    assert sum(1 for c in categories if c["kind"] == "income") == 5
    assert categories[0]["aliases"] == ["吃饭", "午饭", "晚饭", "早餐", "饮料"]
    assert categories[0]["symbolName"] == "fork.knife"
    assert all(c["isDefault"] and c["isEnabled"] for c in categories)
    assert [c["sortOrder"] for c in categories] == list(range(37))


def test_seeding_twice_adds_nothing(tmp_path):
    path = tmp_path / "ledger.db"
    LedgerDB(path).close()
    assert len(LedgerDB(path).categories()) == 37


# --- Schema ------------------------------------------------------------------


def test_the_current_schema_keeps_only_the_ledger_tables(service):
    assert _tables(service.db) == {"ledger_category", "ledger_transaction", "settings"}
    assert _columns(service.db) == {
        "id", "kind_raw", "amount_minor", "currency_code", "occurred_at", "category_id", "title", "merchant",
        "note", "source_raw", "client_request_id", "created_at", "updated_at", "agent_id", "session_id",
    }


@pytest.mark.parametrize("version", [1, 2, 3])
def test_every_older_database_migrates_and_keeps_its_entries(tmp_path, version):
    path = tmp_path / "ledger.db"
    _legacy_database(path, version)
    store = LedgerDB(path)
    try:
        assert store.schema_version == db_module.SCHEMA_VERSION == 4
        item = store.recent(1)[0]
        assert item["title"] == "午饭" and item["source"] == "agent" and item["clientRequestID"] == "c1"
        assert "originalInput" not in item and "aiConfidence" not in item
        # A database from before the callers were logged has none to move onto the entry.
        assert (item["agentId"], item["sessionId"]) == ((None, None) if version == 1 else ("agent-2", "session-2"))
    finally:
        store.close()


def test_the_last_migration_moves_the_callers_onto_the_entry_and_drops_the_call_log(tmp_path):
    path = tmp_path / "ledger.db"
    _legacy_database(path, 3)
    store = LedgerDB(path)
    try:
        assert _tables(store) == {"ledger_category", "ledger_transaction", "settings"}
        assert "original_input" not in _columns(store)
        assert store.get_setting("retain_original_input") is None
        # The pair that sat on the log of the call now sits on the entry the call created.
        item = store.recent(1)[0]
        assert (item["agentId"], item["sessionId"]) == ("agent-2", "session-2")
    finally:
        store.close()


def test_a_schema_two_database_drops_what_only_confirmation_needed(tmp_path):
    path = tmp_path / "ledger.db"
    _legacy_database(path, 2)
    legacy = sqlite3.connect(path)
    stamp = "2026-01-01T00:00:00.000Z"
    legacy.execute(
        "INSERT INTO conversation_record "
        "(id, original_input, assistant_message, outcome_raw, transaction_ids, created_at, updated_at) "
        "VALUES ('c2', '晚饭 20', '待确认：将记录 晚饭', 'pending', '[]', ?, ?)",
        (stamp, stamp),
    )
    legacy.execute("INSERT INTO settings (key, value) VALUES ('automatic_posting', '0')")
    legacy.commit()
    legacy.close()

    store = LedgerDB(path)
    try:
        assert store.schema_version == db_module.SCHEMA_VERSION == 4
        assert "ai_confidence" not in _columns(store)
        indexes = {row["name"] for row in store._conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert "idx_transaction_request" not in indexes
        assert store.get_setting("automatic_posting") is None
    finally:
        store.close()


# --- Ownership ----------------------------------------------------------------


def test_each_entry_keeps_the_conversation_it_came_from(service):
    first = _record(service, agentId="agent-1", sessionId="session-1", title="午饭").change
    _record(service, agentId="agent-2", sessionId="session-2", title="晚饭", amount="20")
    items = {item["title"]: item for item in service.db.recent(10)}
    assert (items["午饭"]["agentId"], items["午饭"]["sessionId"]) == ("agent-1", "session-1")
    assert (items["晚饭"]["agentId"], items["晚饭"]["sessionId"]) == ("agent-2", "session-2")
    # A later call from another conversation, a read or a write, never moves an entry to it.
    service.query({"agentId": "agent-3", "sessionId": "session-3"})
    service.update({"transaction_id": first["transactionId"], "note": "加蛋", "agentId": "agent-3", "sessionId": "session-3"})
    kept = service.db.transaction(first["transactionId"])
    assert (kept["agentId"], kept["sessionId"]) == ("agent-1", "session-1")
    # An entry edited from the panel keeps the pair as well.
    service.db.update(kept["id"], db_module.make_draft(
        id=kept["id"], kind=kept["kind"], amount_minor=4200, occurred_at=kept["occurredAt"],
        category_id=kept["categoryID"], title=kept["title"], source=kept["source"],
    ))
    kept = service.db.transaction(first["transactionId"])
    assert kept["amountMinor"] == 4200 and (kept["agentId"], kept["sessionId"]) == ("agent-1", "session-1")


# --- Recording ---------------------------------------------------------------


def test_record_posts_at_once(service):
    result = _record(service)
    assert result.text.startswith("已记录 [1] 202")
    assert "午饭 ¥35.00 餐饮" in result.text
    assert "本月支出累计 ¥35.00" in result.text
    item = service.db.recent(1)[0]
    assert item["id"] == f"{TRANSACTION_PREFIX}-000000000001"
    assert item["source"] == "agent"
    assert item["amountMinor"] == 3500
    assert "aiConfidence" not in item and "originalInput" not in item
    assert item["clientRequestID"] is None
    assert (item["agentId"], item["sessionId"]) == (None, None)
    assert result.outcome == "completed"
    assert result.change == {"action": "create", "transactionId": item["id"], "occurredAt": item["occurredAt"]}


def test_title_falls_back_to_the_category_name(service):
    _record(service, title=None, amount="20")
    assert service.db.recent(1)[0]["title"] == "餐饮"


def test_income_goes_through_the_same_path(service):
    result = _record(service, kind="income", amount=18000, category="工资", title="工资")
    item = service.db.recent(1)[0]
    assert item["kind"] == "income" and item["categoryID"].endswith("000000000101")
    assert "本月收入累计 ¥18,000.00" in result.text


@pytest.mark.parametrize(
    "overrides, missing",
    [
        ({"amount": None}, "缺少金额"),
        ({"amount": ""}, "缺少金额"),
        ({"category": None}, "缺少分类"),
        ({"category": ""}, "缺少分类"),
    ],
)
def test_missing_key_fields_ask_one_question(service, overrides, missing):
    result = _record(service, **overrides)
    assert result.text.startswith(missing)
    assert "请向用户追问" in result.text
    assert result.outcome == "clarified"
    assert result.change is None
    assert service.db.recent(10) == []


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"category": "星际旅行"}, "AI 选择了无效或类型不符的分类"),
        ({"category": "薪资"}, "AI 选择了无效或类型不符的分类"),
        ({"amount": "1.234"}, "人民币金额最多保留两位小数"),
        ({"amount": "-3"}, "金额必须大于 0"),
        ({"date": "2026-13-45"}, "日期无法识别，请使用 YYYY-MM-DD 或带时间的 ISO 8601 格式"),
        ({"date": "2999-01-01 10:00"}, "账目时间意外落在未来，请确认"),
        ({"kind": "spend"}, "收支类型无法识别，应为 expense 或 income"),
    ],
)
def test_invalid_candidates_never_reach_the_ledger(service, overrides, message):
    result = _record(service, **overrides)
    assert result.text == f"没有入账：{message}"
    assert result.outcome == "failed"
    assert result.change is None
    assert service.db.recent(10) == []


def test_a_disabled_category_is_rejected(service):
    service.db.set_category_enabled(f"{CATEGORY_PREFIX}-000000000001", False)
    result = _record(service)
    assert result.outcome == "failed"
    assert "所选分类已停用" in result.text


def test_date_forms_and_the_future_guard(service):
    result = _record(service, date="2020-01-02 08:30")
    item = service.db.recent(1)[0]
    assert item["occurredAt"].startswith("2020-01-02")
    assert "2020-01-02 08:30" in result.text
    today = local_now().strftime("%Y-%m-%d")
    _record(service, date=today, amount="12", allow_duplicate=True)
    assert len(service.db.recent(10)) == 2


def test_a_bare_past_date_lands_on_local_noon(service):
    from ai_ledger.db import from_iso

    _record(service, date="2020-01-02")
    moment = from_iso(service.db.recent(1)[0]["occurredAt"]).astimezone()
    assert (moment.year, moment.month, moment.day, moment.hour, moment.minute) == (2020, 1, 2, 12, 0)


# --- Direct execution --------------------------------------------------------


def test_delete_removes_the_entry_at_once(service):
    created = _record(service).change
    removed = service.delete({"transaction_id": created["transactionId"]})
    assert removed.outcome == "completed"
    assert removed.change == {"action": "delete", **{key: created[key] for key in ("transactionId", "occurredAt")}}
    assert service.db.recent(10) == []


def test_no_argument_can_park_a_write_or_store_the_original_words(service):
    # Retired arguments may still arrive from a stale tool schema, so they change nothing.
    result = _record(service, original_input="午饭 35", confidence=0.1, requires_confirmation=True)
    assert result.outcome == "completed"
    assert "originalInput" not in service.db.recent(1)[0]
    created = result.change
    changed = service.update({
        "transaction_id": created["transactionId"], "amount": "9", "original_input": "午饭 9", "confidence": 0.1,
    })
    assert changed.outcome == "completed"
    assert changed.change["action"] == "update"
    assert service.db.transaction(created["transactionId"])["amountMinor"] == 900


# --- Duplicates --------------------------------------------------------------


def test_an_identical_entry_moments_later_is_not_posted_twice(service):
    assert _record(service).outcome == "completed"
    again = _record(service)
    assert again.outcome == "no_action"
    assert "没有重复记录" in again.text
    assert len(service.db.recent(10)) == 1
    forced = _record(service, allow_duplicate=True)
    assert forced.outcome == "completed"
    assert len(service.db.recent(10)) == 2


# --- Updates -----------------------------------------------------------------


def test_update_patches_only_the_given_fields(service):
    created = _record(service, merchant="食堂", note="加蛋").change
    code = created["transactionId"].rsplit("-", 1)[1].lstrip("0")
    result = service.update({"transaction_id": f"#{code}", "amount": 43, "category": "小吃"})
    assert result.text.startswith("已修改 [1] 202")
    assert "午饭 ¥43.00 零食" in result.text
    assert result.outcome == "completed"
    assert result.change == {"action": "update", "transactionId": created["transactionId"],
                             "occurredAt": created["occurredAt"]}
    item = service.db.recent(1)[0]
    assert item["title"] == "午饭" and item["merchant"] == "食堂" and item["note"] == "加蛋"
    assert item["amountMinor"] == 4300 and item["source"] == "agent"


def test_update_without_changes_reports_no_action(service):
    created = _record(service).change
    result = service.update({"transaction_id": created["transactionId"], "amount": "35"})
    assert result.outcome == "no_action"
    assert "没有修改" in result.text


def test_update_with_an_unknown_target_fails(service):
    result = service.update({"transaction_id": "999", "amount": "40"})
    assert result.outcome == "failed"
    assert "[编号]" in result.text


# --- Queries -----------------------------------------------------------------


def _seed_three(service):
    _record(service)
    _record(service, amount="18", category="打车", title="打车", allow_duplicate=True)
    _record(service, kind="income", amount=500, category="红包", title="红包")


def test_query_lists_recent_entries_with_their_codes(service):
    _seed_three(service)
    text = service.query({})
    assert text.splitlines()[0] == "最近账目共 3 笔，支出 ¥53.00，收入 ¥500.00："
    assert "[1] " in text and "[2] " in text and "[3] " in text
    assert text.rstrip().splitlines()[-1].startswith("当前时间：")
    assert "星期" in text.rstrip().splitlines()[-1]


def test_query_filters_by_kind_category_and_keyword(service):
    _seed_three(service)
    assert len(service.query({"kind": "income"}).splitlines()) == 3
    only = service.query({"category": "交通"})
    assert "打车" in only and "午饭" not in only
    assert "午饭" not in service.query({"keyword": "打车"})
    assert service.query({"keyword": "不存在的内容"}).startswith("没有找到符合条件的账目")
    assert service.query({"category": "星际旅行"}).startswith("没有找到名为「星际旅行」的分类")


def test_query_honours_a_single_day_and_a_range(service):
    _record(service, date="2020-01-02 08:30")
    day = service.query({"date": "2020-01-02"})
    assert day.startswith("2020年1月2日 共 1 笔")
    assert service.query({"date": "2020-01-03"}).startswith("没有找到符合条件的账目")
    week = service.query({"start_date": "2020-01-01", "end_date": "2020-01-07"})
    assert week.startswith("2020年1月1日 至 2020年1月7日 共 1 笔")
    assert service.query({"date": "不是日期"}).startswith("日期无法识别")


def test_summary_reports_totals_trend_and_top_categories(service):
    _seed_three(service)
    today = local_now().strftime("%Y-%m-%d")
    text = service.summary({"period": "month", "date": today})
    lines = text.splitlines()
    assert lines[0].startswith(f"{today[:4]}年{int(today[5:7])}月")
    assert lines[1].startswith("支出 ¥53.00，上月 ")
    assert lines[2].startswith("收入 ¥500.00，上月 ")
    assert lines[3] == "结余 ¥447.00"
    assert lines[4].startswith("支出分类前 2：餐饮 ¥35.00（66.0%）、交通 ¥18.00（34.0%）")
    assert service.summary({"period": "day"}) == "周期无法识别，应为 week、month 或 year。"


def test_list_categories_shows_codes_and_aliases(service):
    text = service.list_categories({})
    assert "支出（32 个）：" in text and "收入（5 个）：" in text
    assert "[1] 餐饮（别名：吃饭、午饭、晚饭、早餐、饮料）" in text
    assert "[105] 其他" in text
    only_income = service.list_categories({"kind": "income"})
    assert "工资" in only_income and "餐饮" not in only_income


def test_every_tool_is_reachable_through_dispatch(service):
    names = [tool.name for tool in TOOLS]
    assert names == [
        "record_transaction", "update_transaction", "delete_transaction",
        "query_transactions", "get_summary", "list_categories",
    ]
    for tool in TOOLS:
        injected = tool.input_schema["properties"]
        assert "agentId" in injected and "sessionId" in injected
        assert "agentId" not in tool.input_schema.get("required", [])
    write_fields = set(TOOLS[0].input_schema["properties"])
    assert not {"confidence", "requires_confirmation", "original_input"} & write_fields
    assert dispatch(service, "list_categories", {}).text.startswith("可用分类：")
    with pytest.raises(KeyError):
        dispatch(service, "nope", {})


# --- Backup ------------------------------------------------------------------


def test_backup_round_trips_into_a_fresh_ledger(service, tmp_path):
    _record(service)
    _record(service, amount="18", category="打车", title="打车", allow_duplicate=True)
    package = backup.export_json(service.db)
    assert package["schema_version"] == "1.0"
    assert len(package["categories"]) == 37 and len(package["transactions"]) == 2
    other = LedgerService(LedgerDB(tmp_path / "other.db"))
    assert backup.import_json(other.db, package) == 2
    assert backup.import_json(other.db, package) == 0
    items = other.db.recent(10)
    assert all(item["source"] == "imported" for item in items)
    assert sorted(item["title"] for item in items) == sorted(["打车", "午饭"])
    created = other.record({"amount": "1", "category": "餐饮", "title": "x"}).change
    assert created["transactionId"].endswith("000000000003")


def test_a_reference_app_backup_imports_and_its_ai_source_becomes_imported(service):
    package = {
        "schema_version": "1.0",
        "exported_at": "2026-01-01T00:00:00Z",
        "categories": [{
            "id": f"{CATEGORY_PREFIX}-000000000001", "kind": "expense", "name": "餐饮",
            "symbolName": "fork.knife", "colorHex": "F4A51C", "isDefault": True, "isEnabled": True,
            "sortOrder": 0, "aliases": ["吃饭"],
        }],
        "transactions": [{
            "id": "11111111-2222-4333-8444-555555555555", "kind": "expense", "amountMinor": 3200,
            "currencyCode": "CNY", "occurredAt": "2026-01-02T04:00:00Z", "categoryID": f"{CATEGORY_PREFIX}-000000000001",
            "title": "午饭", "merchant": None, "note": None, "source": "ai", "originalInput": "午饭 32",
            "aiConfidence": 0.97, "clientRequestID": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            "createdAt": "2026-01-02T04:00:01Z", "updatedAt": "2026-01-02T04:00:01Z",
        }],
    }
    assert backup.import_json(service.db, package) == 1
    item = service.db.recent(1)[0]
    assert item["source"] == "imported" and item["clientRequestID"] == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    exported = backup.export_json(service.db)["transactions"][0]
    assert not {"originalInput", "aiConfidence"} & (item.keys() | exported.keys())


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda p: p.update(schema_version="9.9"), "备份版本暂不支持"),
        (lambda p: p["transactions"].__setitem__(0, {**p["transactions"][0], "amountMinor": 0}), "备份包含无效账目"),
        (lambda p: p["transactions"].__setitem__(0, {**p["transactions"][0], "categoryID": "missing"}), "备份缺少账目所引用的分类"),
    ],
)
def test_bad_backups_are_rejected_before_anything_is_written(service, mutate, message):
    _record(service)
    package = backup.export_json(service.db)
    mutate(package)
    other = LedgerDB(service.db.path.with_name("fresh.db"))
    try:
        with pytest.raises(BackupError, match=message):
            backup.import_json(other, package)
        assert other.recent(10) == []
    finally:
        other.close()


def test_csv_export_lists_every_entry_oldest_first(service):
    _record(service, date="2020-01-02 08:30", amount="12")
    _record(service, amount="18", category="打车", title="打车", allow_duplicate=True)
    lines = backup.export_csv(service.db).lstrip("\ufeff").splitlines()
    assert lines[0] == "id,type,amount,currency,occurred_at,category,title,merchant,note,source"
    assert len(lines) == 3
    assert '"12","CNY"' in lines[1] and lines[1].endswith('"agent"')
    assert '"午饭"' in lines[1] and "餐饮" in lines[1]


def test_clearing_every_entry_keeps_categories(service):
    _record(service)
    assert service.db.clear_transactions() == 1
    assert service.db.recent(10) == []
    assert len(service.db.categories()) == 37
