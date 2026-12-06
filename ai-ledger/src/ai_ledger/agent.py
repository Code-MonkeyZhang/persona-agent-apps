"""
Agent-facing ledger logic ported from the reference app.

The reference app asked a hosted model for candidates and guarded every write
with deterministic rules. Here the platform Agent plays the model: it calls a
tool with candidate fields, and the same rules decide whether the candidate is
clarified or posted. Nothing from the Agent reaches the ledger without passing
validation. Whether to ask the user before a change is the Agent's decision in
the conversation, so every write tool executes at once.

A write tool reports three things: the text for the Agent, how the call ended
and, when it reached the ledger, the entry it touched. The panel uses the last
one to bring that entry into view. The app keeps no log of single calls beyond
its own log file, because the Agent that made the call keeps the conversation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from . import money
from .db import (
    CategoryUnavailable,
    LedgerDB,
    LedgerError,
    make_draft,
    to_iso,
)
from .ids import TRANSACTION_PREFIX, display_id, short_code, stable_id

# The platform injects both into every Agent App tool call and overwrites
# whatever the model put there. They name the conversation a call came from.
INJECTED_PARAMS = ("agentId", "sessionId")
FUTURE_TOLERANCE = timedelta(minutes=5)
DUPLICATE_WINDOW_SECONDS = 120
QUERY_LIMIT = 500
RECENT_LIMIT = 10

KINDS = ("expense", "income")
KIND_TITLE = {"expense": "支出", "income": "收入"}
_WEEKDAYS = "一二三四五六日"


class NeedsInfo(Exception):
    """A required field is missing and the user has to answer one question."""

    def __init__(self, agent_text: str) -> None:
        super().__init__(agent_text)
        self.agent_text = agent_text


@dataclass
class ToolResult:
    """What a tool tells the Agent, how a write ended and the entry it changed.

    outcome is completed, clarified, no_action or failed for a write tool and
    None for a read tool. change is set only when the ledger was written to.
    """

    text: str
    outcome: str | None = None
    change: dict | None = None


# --- Time helpers -----------------------------------------------------------


def local_now() -> datetime:
    """The current moment as an aware datetime in the server's local zone."""
    return datetime.now().astimezone()


def parse_moment(text: object, now: datetime) -> datetime | None:
    """Parse the date forms an Agent may send into an aware local datetime.

    A bare date means the current time when it is today, noon otherwise.
    """
    raw = str(text).strip()
    if not raw:
        return None
    candidate = raw.replace("/", "-")
    if candidate.endswith("Z") or candidate.endswith("z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=now.tzinfo)
    if len(raw) == 10:
        value = now if value.date() == now.date() else datetime.combine(value.date(), time(12, 0), tzinfo=now.tzinfo)
    return value


def _start_of_day(value: datetime) -> datetime:
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _start_of_month(value: datetime) -> datetime:
    return _start_of_day(value.replace(day=1))


def _next_month(value: datetime) -> datetime:
    return _start_of_month(value.replace(day=28) + timedelta(days=4))


def period_window(anchor: datetime, period: str) -> tuple[datetime, datetime]:
    """[start, end) of the week, month or year containing the anchor."""
    day = _start_of_day(anchor)
    if period == "week":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=7)
    if period == "year":
        start = day.replace(month=1, day=1)
        return start, start.replace(year=start.year + 1)
    start = _start_of_month(day)
    return start, _next_month(start)


def previous_window(start: datetime, period: str) -> tuple[datetime, datetime]:
    """The window of the same length that comes right before the given start."""
    if period == "week":
        return start - timedelta(days=7), start
    if period == "year":
        return start.replace(year=start.year - 1), start
    return _start_of_month(start - timedelta(days=1)), start


def period_title(start: datetime, end: datetime, period: str) -> str:
    """Human readable name of a window, matching the analytics page."""
    if period == "week":
        last = end - timedelta(days=1)
        return f"{start.year}年{start.month}月{start.day}日–{last.month}月{last.day}日"
    if period == "year":
        return f"{start.year}年"
    return f"{start.year}年{start.month}月"


def _stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M")


def _now_line(now: datetime) -> str:
    return f"当前时间：{_stamp(now)} 星期{_WEEKDAYS[now.weekday()]}"


def _moment(iso_text: str) -> datetime:
    return datetime.fromisoformat(iso_text.replace("Z", "+00:00")).astimezone()


# --- Small argument helpers -------------------------------------------------


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _clean(value: object) -> str | None:
    """Trim text and turn an empty value into None."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _amount(value: object) -> int:
    """Minor units of an amount, with money errors raised as ledger errors."""
    try:
        return money.minor_units(value)
    except ValueError as e:
        raise LedgerError(str(e)) from e


def _kind(value: object, default: str) -> str:
    if _is_blank(value):
        return default
    kind = str(value).strip().lower()
    if kind not in KINDS:
        raise LedgerError("收支类型无法识别，应为 expense 或 income")
    return kind


def _origin(args: dict) -> dict:
    """The Agent and the session the platform names for this call.

    Both are read from the injected parameters and are stored on the entry the
    call creates, one pair per entry and never one global value, so a later
    message about that entry can go back to the conversation it came from.
    """
    named = {key: args[key] for key in INJECTED_PARAMS if isinstance(args.get(key), str) and args[key]}
    return {"agent_id": named.get("agentId"), "session_id": named.get("sessionId")}


def _change(action: str, item: dict) -> dict:
    """What the panel needs to bring the entry a write touched into view."""
    return {"action": action, "transactionId": item["id"], "occurredAt": item["occurredAt"]}


def _trend(current: int, previous: int) -> str:
    """Direction and size of a change against the previous period."""
    if previous == 0:
        return "上期无记录" if current else "持平"
    if current == previous:
        return "持平"
    ratio = (current - previous) / previous * 100
    arrow = "↑" if ratio > 0 else "↓"
    return f"{arrow}{abs(ratio):.1f}%"


# --- Service ----------------------------------------------------------------


class LedgerService:
    """Validation and execution for the ledger."""

    def __init__(self, db: LedgerDB) -> None:
        self._db = db

    @property
    def db(self) -> LedgerDB:
        return self._db

    # --- Agent tools: write path --------------------------------------------

    def record(self, args: dict) -> ToolResult:
        """Post one new entry at once, unless the same one was posted moments ago."""
        try:
            draft = self._candidate(args, None)
            duplicate = None if args.get("allow_duplicate") else self._find_duplicate(draft)
        except NeedsInfo as e:
            return ToolResult(e.agent_text, "clarified")
        except LedgerError as e:
            return ToolResult(f"没有入账：{e}", "failed")
        if duplicate is not None:
            text = (
                f"这笔账刚刚已经记过（[{display_id(duplicate['id'])}] {duplicate['title']} "
                f"{money.currency(duplicate['amountMinor'])}），没有重复记录。"
                "用户确实要再记一笔时，带上 allow_duplicate=true 重新调用。"
            )
            return ToolResult(text, "no_action")

        item = self._db.insert([{**draft, **_origin(args)}])[0]
        text = (
            f"已记录 [{display_id(item['id'])}] {_stamp(_moment(item['occurredAt']))} {item['title']} "
            f"{money.currency(item['amountMinor'])} {self._category_name(item['categoryID'])}。"
        )
        text += f"本月{KIND_TITLE[item['kind']]}累计 {money.currency(self._month_total(item))}"
        return ToolResult(text, "completed", _change("create", item))

    def update(self, args: dict) -> ToolResult:
        """Patch one entry at once."""
        target = self._find_transaction(args.get("transaction_id"))
        if target is None:
            return ToolResult(
                "没有找到要修改的账目。请先用 query_transactions 查询，并使用返回里每条前面的 [编号]。", "failed",
            )
        try:
            draft = self._candidate(args, target)
        except NeedsInfo as e:
            return ToolResult(e.agent_text, "clarified")
        except LedgerError as e:
            return ToolResult(f"没有修改：{e}", "failed")
        if not self._describe_changes(target, draft):
            return ToolResult("这些字段与现有账目相同，没有修改。", "no_action")
        item = self._db.update(target["id"], draft)
        text = (
            f"已修改 [{display_id(item['id'])}] {_stamp(_moment(item['occurredAt']))} {item['title']} "
            f"{money.currency(item['amountMinor'])} {self._category_name(item['categoryID'])}。"
        )
        return ToolResult(text, "completed", _change("update", item))

    def delete(self, args: dict) -> ToolResult:
        """Delete one entry at once. Asking the user first is the Agent's job in the conversation."""
        target = self._find_transaction(args.get("transaction_id"))
        if target is None:
            return ToolResult(
                "没有找到要删除的账目。请先用 query_transactions 查询，并使用返回里每条前面的 [编号]。", "failed",
            )
        self._db.delete(target["id"])
        text = (
            f"已删除 [{display_id(target['id'])}] {_stamp(_moment(target['occurredAt']))} "
            f"{target['title']} {money.currency(target['amountMinor'])}。"
        )
        return ToolResult(text, "completed", _change("delete", target))

    # --- Agent tools: read path ---------------------------------------------

    def query(self, args: dict) -> str:
        """List entries by range and filters, every line starting with its code."""
        now = local_now()
        kind = None if _is_blank(args.get("kind")) else _kind(args.get("kind"), "expense")
        keyword = _clean(args.get("keyword"))
        category = self._resolve_category(args.get("category"), kind)
        if not _is_blank(args.get("category")) and category is None:
            return f"没有找到名为「{args['category']}」的分类，可用 list_categories 查看。"
        try:
            start, end, label = self._range(args, now)
        except LedgerError as e:
            return f"{e}"
        rows = self._db.recent(QUERY_LIMIT * 4) if start is None else self._db.transactions(to_iso(start), to_iso(end))
        selected = [
            row for row in rows
            if (kind is None or row["kind"] == kind)
            and (category is None or row["categoryID"] == category["id"])
            and (keyword is None or keyword.casefold() in self._haystack(row).casefold())
        ]
        default_limit = QUERY_LIMIT if start is not None else RECENT_LIMIT
        limit = args.get("limit")
        try:
            limit = default_limit if limit is None or isinstance(limit, bool) else max(0, min(int(limit), QUERY_LIMIT))
        except (TypeError, ValueError):
            limit = default_limit
        shown = selected[:limit]
        if not shown:
            return f"没有找到符合条件的账目。\n{_now_line(now)}"
        scope = label if label else "最近账目"
        totals = self._totals(selected)
        lines = [
            f"{scope}共 {len(selected)} 笔，支出 {money.currency(totals['expense'])}，收入 {money.currency(totals['income'])}："
        ]
        for row in shown:
            lines.append(self._line(row))
        lines.append(_now_line(now))
        return "\n".join(lines)

    def summary(self, args: dict) -> str:
        """Totals, trend against the previous period and top categories."""
        now = local_now()
        period = str(args.get("period") or "month").strip().lower()
        if period not in ("week", "month", "year"):
            return "周期无法识别，应为 week、month 或 year。"
        anchor = now
        if not _is_blank(args.get("date")):
            anchor = parse_moment(args["date"], now)
            if anchor is None:
                return "日期无法识别，请使用 YYYY-MM-DD 格式。"
        start, end = period_window(anchor, period)
        prev_start, prev_end = previous_window(start, period)
        current = self._db.summary(to_iso(start), to_iso(end))
        previous = self._db.summary(to_iso(prev_start), to_iso(prev_end))
        unit = {"week": "上周", "month": "上月", "year": "上年"}[period]
        lines = [period_title(start, end, period)]
        for kind in KINDS:
            amount = current[f"{kind}Minor"]
            lines.append(f"{KIND_TITLE[kind]} {money.currency(amount)}，{unit} {self._trend_text(amount, previous[f'{kind}Minor'])}")
        lines.append(f"结余 {money.currency(current['balanceMinor'])}")
        for kind in KINDS:
            amount = current[f"{kind}Minor"]
            if amount == 0:
                continue
            tops = self._db.category_totals(to_iso(start), to_iso(end), kind)[:5]
            parts = [
                f"{self._category_name(category_id)} {money.currency(total)}（{total / amount * 100:.1f}%）"
                for category_id, total in tops
            ]
            lines.append(f"{KIND_TITLE[kind]}分类前 {len(tops)}：" + "、".join(parts))
        lines.append(_now_line(now))
        return "\n".join(lines)

    def list_categories(self, args: dict) -> str:
        """Enabled categories per kind with the aliases the Agent may use."""
        now = local_now()
        wanted = None if _is_blank(args.get("kind")) else _kind(args.get("kind"), "expense")
        lines = ["可用分类："]
        for kind in KINDS:
            if wanted is not None and kind != wanted:
                continue
            categories = self._db.categories(kind=kind, enabled_only=True)
            lines.append(f"{KIND_TITLE[kind]}（{len(categories)} 个）：")
            for category in categories:
                aliases = "、".join(category["aliases"])
                suffix = f"（别名：{aliases}）" if aliases else ""
                lines.append(f"  [{display_id(category['id'])}] {category['name']}{suffix}")
        lines.append(_now_line(now))
        return "\n".join(lines)

    # --- Candidate building and validation ----------------------------------

    def _candidate(self, args: dict, existing: dict | None) -> dict:
        """Validate Agent supplied fields and turn them into an entry draft.

        A missing amount or category raises NeedsInfo so the Agent asks the
        user one question. Everything else that fails is a hard error.
        """
        now = local_now()
        if existing is None:
            kind = _kind(args.get("kind"), "expense")
            if _is_blank(args.get("amount")):
                raise NeedsInfo("缺少金额，暂未入账。请向用户追问：这笔账是多少钱？不要替用户猜金额。")
            amount_minor = _amount(args["amount"])
            category = None
            if not _is_blank(args.get("category")):
                category = self._resolve_category(args["category"], kind)
                if category is None:
                    raise LedgerError("AI 选择了无效或类型不符的分类")
            if category is None:
                raise NeedsInfo(
                    "缺少分类，暂未入账。请向用户追问这笔账属于哪个分类，可选项用 list_categories 查询。",
                )
            if not category["isEnabled"]:
                raise CategoryUnavailable
            title = _clean(args.get("title")) or category["name"]
            moment = now if _is_blank(args.get("date")) else parse_moment(args["date"], now)
            merchant = _clean(args.get("merchant"))
            note = _clean(args.get("note"))
            source = "agent"
        else:
            kind = _kind(args.get("kind"), existing["kind"])
            amount_minor = existing["amountMinor"] if _is_blank(args.get("amount")) else _amount(args["amount"])
            category = self._db.category(existing["categoryID"])
            if not _is_blank(args.get("category")):
                category = self._resolve_category(args["category"], kind)
                if category is None:
                    raise LedgerError("AI 选择了无效或类型不符的分类")
            assert category is not None
            if category["kind"] != kind:
                raise LedgerError("分类与收支类型不匹配")
            if not category["isEnabled"]:
                raise CategoryUnavailable
            title = existing["title"] if args.get("title") is None else (_clean(args.get("title")) or "")
            if not title:
                raise LedgerError("AI 结果缺少标题")
            if _is_blank(args.get("date")):
                moment = _moment(existing["occurredAt"])
            else:
                moment = parse_moment(args["date"], now)
            merchant = existing["merchant"] if args.get("merchant") is None else _clean(args.get("merchant"))
            note = existing["note"] if args.get("note") is None else _clean(args.get("note"))
            source = "agent"
        if moment is None:
            raise LedgerError("日期无法识别，请使用 YYYY-MM-DD 或带时间的 ISO 8601 格式")
        if moment > now + FUTURE_TOLERANCE:
            raise LedgerError("账目时间意外落在未来，请确认")
        return make_draft(
            id=existing["id"] if existing is not None else None,
            kind=kind,
            amount_minor=amount_minor,
            occurred_at=to_iso(moment),
            category_id=category["id"],
            title=title,
            merchant=merchant,
            note=note,
            source=source,
            client_request_id=existing["clientRequestID"] if existing is not None else None,
            currency_code=existing["currencyCode"] if existing is not None else "CNY",
        )

    def _find_duplicate(self, draft: dict) -> dict | None:
        return self._db.find_recent_duplicate(draft, DUPLICATE_WINDOW_SECONDS)

    def _find_transaction(self, reference: object) -> dict | None:
        """Look an entry up by full id or by the short code tools print."""
        text = _clean(reference)
        if text is None:
            return None
        found = self._db.transaction(text)
        if found is not None:
            return found
        digits = text.lstrip("#[")
        if digits.isdigit():
            return self._db.transaction(stable_id(TRANSACTION_PREFIX, int(digits)))
        return None

    def _resolve_category(self, reference: object, kind: str | None) -> dict | None:
        """Find a category by id, short code, name or alias within one kind."""
        text = _clean(reference)
        if text is None:
            return None
        categories = self._db.categories(kind=kind)
        lowered = text.casefold()
        number = text.lstrip("#")
        for category in categories:
            if lowered == category["id"].casefold():
                return category
            if number.isdigit() and short_code(category["id"]) == number:
                return category
        for category in categories:
            if lowered in {name.casefold() for name in (category["name"], *category["aliases"])}:
                return category
        return None

    # --- Text helpers --------------------------------------------------------

    def _category_name(self, category_id: str) -> str:
        category = self._db.category(category_id)
        return category["name"] if category else "已停用分类"

    def _month_total(self, item: dict) -> int:
        start, end = period_window(_moment(item["occurredAt"]), "month")
        return self._db.summary(to_iso(start), to_iso(end))[f"{item['kind']}Minor"]

    def _line(self, row: dict) -> str:
        parts = [f"[{display_id(row['id'])}]", _stamp(_moment(row["occurredAt"])), KIND_TITLE[row["kind"]],
                 row["title"], money.currency(row["amountMinor"]), self._category_name(row["categoryID"])]
        extras = []
        if row["merchant"]:
            extras.append(f"商户：{row['merchant']}")
        if row["note"]:
            extras.append(f"备注：{row['note']}")
        return " ".join(parts) + ("（" + "，".join(extras) + "）" if extras else "")

    @staticmethod
    def _haystack(row: dict) -> str:
        return " ".join(part for part in (row["title"], row["merchant"], row["note"]) if part)

    def _range(self, args: dict, now: datetime) -> tuple[datetime | None, datetime | None, str | None]:
        """Resolve the date filters of a query into [start, end) and a label."""
        if not _is_blank(args.get("date")):
            day = parse_moment(str(args["date"]).strip()[:10], now)
            if day is None:
                raise LedgerError("日期无法识别，请使用 YYYY-MM-DD 格式")
            start = _start_of_day(day)
            return start, start + timedelta(days=1), f"{start.year}年{start.month}月{start.day}日 "
        if _is_blank(args.get("start_date")) and _is_blank(args.get("end_date")):
            return None, None, None
        start = end_day = None
        if not _is_blank(args.get("start_date")):
            start = _start_of_day(parse_moment(str(args["start_date"]).strip()[:10], now) or now)
        if not _is_blank(args.get("end_date")):
            parsed = parse_moment(str(args["end_date"]).strip()[:10], now)
            if parsed is None:
                raise LedgerError("日期无法识别，请使用 YYYY-MM-DD 格式")
            end_day = _start_of_day(parsed)
        if start is None:
            start = datetime(2000, 1, 1, tzinfo=now.tzinfo)
        end = end_day + timedelta(days=1) if end_day else now + timedelta(days=1)
        last = end - timedelta(days=1)
        label = f"{start.year}年{start.month}月{start.day}日 至 {last.year}年{last.month}月{last.day}日 "
        return start, end, label

    def _totals(self, rows: list[dict]) -> dict:
        return {
            kind: sum(row["amountMinor"] for row in rows if row["kind"] == kind)
            for kind in KINDS
        }

    def _trend_text(self, current: int, previous: int) -> str:
        return _trend(current, previous)

    def _describe_changes(self, before: dict, after: dict) -> list[str]:
        """Human readable differences between an entry and its candidate."""
        changes = []
        if before["amountMinor"] != after["amount_minor"]:
            changes.append(f"金额 {money.currency(before['amountMinor'])} → {money.currency(after['amount_minor'])}")
        if before["categoryID"] != after["category_id"]:
            changes.append(f"分类 {self._category_name(before['categoryID'])} → {self._category_name(after['category_id'])}")
        if before["kind"] != after["kind"]:
            changes.append(f"类型 {KIND_TITLE[before['kind']]} → {KIND_TITLE[after['kind']]}")
        if before["title"] != after["title"]:
            changes.append(f"标题「{before['title']}」→「{after['title']}」")
        if before["occurredAt"] != after["occurred_at"]:
            changes.append(f"时间 {_stamp(_moment(before['occurredAt']))} → {_stamp(_moment(after['occurred_at']))}")
        if (before["merchant"] or None) != after["merchant"]:
            changes.append(f"商户 {before['merchant'] or '无'} → {after['merchant'] or '无'}")
        if (before["note"] or None) != after["note"]:
            changes.append(f"备注 {before['note'] or '无'} → {after['note'] or '无'}")
        return changes
