"""
SQLite persistence for the AI ledger.

The tables mirror the SwiftData models of the reference app:
- ledger_category: built-in and custom categories
- ledger_transaction: one row per posted entry, amount kept in minor units
- settings: key-value store replacing the reference app's UserDefaults

Two things differ from the reference on purpose. Transactions get ids from a
server side counter embedded in a UUID, and an entry the Agent posts also
records which Agent and which session created it, because the platform injects
both into every call and a later message about that entry has to go back to
exactly that conversation.

The reference app's own AI tables, its chat turns and its log of every model
request, have no counterpart here. The model is the platform Agent, which
keeps its own history, so schema 4 dropped them.

Schema versioning via PRAGMA user_version leaves room for later migrations.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from .catalog import defaults
from .ids import TRANSACTION_PREFIX, short_code, stable_id
from .log import log

SCHEMA_VERSION = 4

# The shape a database was created with up to schema 1. The migrations below
# bring every database to the current version, so this text stays as it was.
_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS ledger_category (
    id          TEXT PRIMARY KEY,
    kind_raw    TEXT NOT NULL CHECK (kind_raw IN ('expense', 'income')),
    name        TEXT NOT NULL,
    symbol_name TEXT NOT NULL,
    color_hex   TEXT NOT NULL,
    is_default  INTEGER NOT NULL DEFAULT 0,
    is_enabled  INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    aliases     TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_transaction (
    id                TEXT PRIMARY KEY,
    kind_raw          TEXT NOT NULL CHECK (kind_raw IN ('expense', 'income')),
    amount_minor      INTEGER NOT NULL CHECK (amount_minor > 0),
    currency_code     TEXT NOT NULL DEFAULT 'CNY',
    occurred_at       TEXT NOT NULL,
    category_id       TEXT NOT NULL,
    title             TEXT NOT NULL,
    merchant          TEXT,
    note              TEXT,
    source_raw        TEXT NOT NULL CHECK (source_raw IN ('manual', 'agent', 'imported')),
    original_input    TEXT,
    ai_confidence     REAL,
    client_request_id TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_transaction_occurred
    ON ledger_transaction (occurred_at);
CREATE INDEX IF NOT EXISTS idx_transaction_request
    ON ledger_transaction (client_request_id);
CREATE INDEX IF NOT EXISTS idx_transaction_created
    ON ledger_transaction (created_at);

CREATE TABLE IF NOT EXISTS agent_turn (
    id          TEXT PRIMARY KEY,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversation_record (
    id                TEXT PRIMARY KEY,
    original_input    TEXT NOT NULL,
    assistant_message TEXT NOT NULL,
    outcome_raw       TEXT NOT NULL CHECK (
        outcome_raw IN ('completed', 'pending', 'clarified', 'no_action', 'failed')
    ),
    transaction_ids   TEXT NOT NULL DEFAULT '[]',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conversation_created
    ON conversation_record (created_at);

CREATE TABLE IF NOT EXISTS conversation_debug_payload (
    conversation_id  TEXT PRIMARY KEY,
    effective_prompt TEXT NOT NULL,
    raw_api_response TEXT,
    undo_payload     TEXT,
    is_undone        INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Schema 2 keeps the Agent and the session that issued each tool call next to
# the call itself, one pair per conversation record and never a global value.
_MIGRATION_2 = (
    "ALTER TABLE conversation_debug_payload ADD COLUMN agent_id TEXT",
    "ALTER TABLE conversation_debug_payload ADD COLUMN session_id TEXT",
)

# Schema 3 drops what only the in-app confirmation step needed: the confidence
# a hosted model reported for an entry, the index that served replaying a
# parked call, the parked records themselves and the automatic posting switch.
_MIGRATION_3 = (
    "ALTER TABLE ledger_transaction DROP COLUMN ai_confidence",
    "DROP INDEX IF EXISTS idx_transaction_request",
    "UPDATE conversation_record SET outcome_raw = 'failed', "
    "assistant_message = '这一版起不再有待确认的步骤，这次操作没有执行' WHERE outcome_raw = 'pending'",
    "DELETE FROM settings WHERE key = 'automatic_posting'",
)

# Schema 4 drops the log of every Agent call and the switch that decided
# whether it kept the user's words. The Agent and the session that issued a
# call move from that log onto the entry the call created. The chat turn table
# of the reference app has never been written and goes as well.
_MIGRATION_4 = (
    "ALTER TABLE ledger_transaction ADD COLUMN agent_id TEXT",
    "ALTER TABLE ledger_transaction ADD COLUMN session_id TEXT",
    "UPDATE ledger_transaction SET "
    "agent_id = (SELECT d.agent_id FROM conversation_debug_payload d "
    "WHERE d.conversation_id = ledger_transaction.client_request_id), "
    "session_id = (SELECT d.session_id FROM conversation_debug_payload d "
    "WHERE d.conversation_id = ledger_transaction.client_request_id) "
    "WHERE source_raw = 'agent'",
    "ALTER TABLE ledger_transaction DROP COLUMN original_input",
    "DROP TABLE IF EXISTS conversation_record",
    "DROP TABLE IF EXISTS conversation_debug_payload",
    "DROP TABLE IF EXISTS agent_turn",
    "DELETE FROM settings WHERE key = 'retain_original_input'",
)

# Each step brings a database of the previous version to its own.
_MIGRATIONS = (
    (2, _MIGRATION_2),
    (3, _MIGRATION_3),
    (4, _MIGRATION_4),
)


# --- Errors -----------------------------------------------------------------


class LedgerError(ValueError):
    """A ledger operation failed with a message meant for the user."""

    message = "账本操作失败"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)


class InvalidAmount(LedgerError):
    message = "金额必须大于 0"


class CategoryUnavailable(LedgerError):
    message = "所选分类已停用，请重新选择"


class CategoryKindMismatch(LedgerError):
    message = "分类与收支类型不匹配"


class TransactionNotFound(LedgerError):
    message = "没有找到要修改的账目"


# --- Time helpers -----------------------------------------------------------


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime) -> str:
    """UTC timestamp with millisecond precision, sortable as text."""
    moment = value.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def from_iso(text: str | None) -> datetime | None:
    """Parse a stored or client timestamp, or None when the text is not one."""
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


# --- Drafts and row shapes --------------------------------------------------


def make_draft(
    *,
    kind: str,
    amount_minor: int,
    occurred_at: str,
    category_id: str,
    title: str,
    merchant: str | None = None,
    note: str | None = None,
    source: str,
    client_request_id: str | None = None,
    currency_code: str = "CNY",
    agent_id: str | None = None,
    session_id: str | None = None,
    id: str | None = None,
) -> dict:
    """Build the JSON-friendly shape every insert and update works with.

    agent_id and session_id are only read by an insert. They name the
    conversation that created the entry and stay with it from then on.
    """
    return {
        "id": id,
        "kind": kind,
        "amount_minor": amount_minor,
        "currency_code": currency_code,
        "occurred_at": occurred_at,
        "category_id": category_id,
        "title": title,
        "merchant": merchant,
        "note": note,
        "source": source,
        "client_request_id": client_request_id,
        "agent_id": agent_id,
        "session_id": session_id,
    }


def _category(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind_raw"],
        "name": row["name"],
        "symbolName": row["symbol_name"],
        "colorHex": row["color_hex"],
        "isDefault": bool(row["is_default"]),
        "isEnabled": bool(row["is_enabled"]),
        "sortOrder": row["sort_order"],
        "aliases": json.loads(row["aliases"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _transaction(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind_raw"],
        "amountMinor": row["amount_minor"],
        "currencyCode": row["currency_code"],
        "occurredAt": row["occurred_at"],
        "categoryID": row["category_id"],
        "title": row["title"],
        "merchant": row["merchant"],
        "note": row["note"],
        "source": row["source_raw"],
        "clientRequestID": row["client_request_id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "agentId": row["agent_id"],
        "sessionId": row["session_id"],
    }


# --- Store ------------------------------------------------------------------


def _locked(method):
    """Hold the store lock for a whole method so its statements never interleave.

    The lock is reentrant, so public methods may call each other freely.
    """
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return guarded


class LedgerDB:
    """SQLite-backed ledger store shared by the MCP and HTTP channels."""

    def __init__(self, db_path: Path, seed: bool = True) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self._lock = threading.RLock()
        # The connection may be touched from another thread, so access is
        # serialized by the lock instead of by the thread it was opened on.
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()
        if seed:
            self.seed_categories()
        log("INFO", "db_ready", path=str(db_path), schema=self.schema_version)

    @property
    def schema_version(self) -> int:
        return self._conn.execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self) -> None:
        """Apply every schema step the database has not seen yet, in order."""
        if self.schema_version < 1:
            self._conn.executescript(_SCHEMA_V1)
            self._conn.execute("PRAGMA user_version = 1")
            self._conn.commit()
            log("INFO", "db_migrated", version=1)
        for version, statements in _MIGRATIONS:
            if self.schema_version >= version:
                continue
            for statement in statements:
                self._conn.execute(statement)
            self._conn.execute(f"PRAGMA user_version = {version}")
            self._conn.commit()
            log("INFO", "db_migrated", version=version)

    def seed_categories(self) -> None:
        """Insert every built-in category that is not present yet."""
        existing = {row["id"] for row in self._conn.execute("SELECT id FROM ledger_category")}
        for seed in defaults():
            if seed["id"] in existing:
                continue
            now = to_iso(utcnow())
            self._conn.execute(
                "INSERT INTO ledger_category "
                "(id, kind_raw, name, symbol_name, color_hex, is_default, is_enabled, sort_order, aliases, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    seed["id"], seed["kind"], seed["name"], seed["symbolName"], seed["colorHex"],
                    int(seed["isDefault"]), int(seed["isEnabled"]), seed["sortOrder"],
                    json.dumps(seed["aliases"], ensure_ascii=False), now, now,
                ),
            )
        self._conn.commit()

    # --- Categories ----------------------------------------------------------

    def categories(self, kind: str | None = None, enabled_only: bool = False) -> list[dict]:
        """Categories in display order, optionally narrowed by kind and state."""
        rows = self._conn.execute(
            "SELECT * FROM ledger_category ORDER BY sort_order, name"
        ).fetchall()
        return [
            _category(r) for r in rows
            if (not enabled_only or r["is_enabled"]) and (kind is None or r["kind_raw"] == kind)
        ]

    def category(self, category_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM ledger_category WHERE id = ? COLLATE NOCASE", (category_id,)
        ).fetchone()
        return _category(row) if row else None

    def save_category(self, category_id: str, kind: str, name: str, symbol_name: str,
                      color_hex: str, aliases: list[str], is_enabled: bool = True,
                      sort_order: int | None = None, is_default: bool = False) -> dict:
        """Insert a category or update an existing one in place."""
        now = to_iso(utcnow())
        existing = self.category(category_id)
        if existing:
            self._conn.execute(
                "UPDATE ledger_category SET kind_raw = ?, name = ?, symbol_name = ?, color_hex = ?, "
                "is_enabled = ?, aliases = ?, sort_order = ?, updated_at = ? WHERE id = ?",
                (kind, name, symbol_name, color_hex, int(is_enabled),
                 json.dumps(aliases, ensure_ascii=False),
                 existing["sortOrder"] if sort_order is None else sort_order, now, existing["id"]),
            )
        else:
            self._conn.execute(
                "INSERT INTO ledger_category "
                "(id, kind_raw, name, symbol_name, color_hex, is_default, is_enabled, sort_order, aliases, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (category_id, kind, name, symbol_name, color_hex, int(is_default), int(is_enabled),
                 1000 if sort_order is None else sort_order,
                 json.dumps(aliases, ensure_ascii=False), now, now),
            )
        self._conn.commit()
        return self.category(category_id)  # type: ignore[return-value]

    def set_category_enabled(self, category_id: str, enabled: bool) -> dict:
        """Flip the switch that decides whether a category accepts new entries."""
        self._conn.execute(
            "UPDATE ledger_category SET is_enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), to_iso(utcnow()), category_id),
        )
        self._conn.commit()
        return self.category(category_id)  # type: ignore[return-value]

    # --- Transactions --------------------------------------------------------

    def transactions(self, start: str, end: str) -> list[dict]:
        """Entries whose occurred_at falls in [start, end), newest first."""
        rows = self._conn.execute(
            "SELECT * FROM ledger_transaction WHERE occurred_at >= ? AND occurred_at < ? "
            "ORDER BY occurred_at DESC, created_at DESC LIMIT 10000",
            (start, end),
        ).fetchall()
        return [_transaction(r) for r in rows]

    def recent(self, limit: int) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM ledger_transaction ORDER BY occurred_at DESC, created_at DESC LIMIT ?",
            (max(0, limit),),
        ).fetchall()
        return [_transaction(r) for r in rows]

    def all_transactions(self, limit: int = 100_000) -> list[dict]:
        """Every entry newest first, for exports and filters the UI composes."""
        return self.recent(limit)

    def transaction(self, transaction_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM ledger_transaction WHERE id = ? COLLATE NOCASE", (transaction_id,)
        ).fetchone()
        return _transaction(row) if row else None

    def find_recent_duplicate(self, draft: dict, within_seconds: int) -> dict | None:
        """An Agent entry with the same content created inside the time window.

        Retried tool calls arrive without a shared request id, so identical
        content posted moments apart is treated as the same request.
        """
        cutoff = to_iso(utcnow() - timedelta(seconds=within_seconds))
        row = self._conn.execute(
            "SELECT * FROM ledger_transaction WHERE source_raw = 'agent' AND kind_raw = ? "
            "AND amount_minor = ? AND category_id = ? AND title = ? AND created_at >= ? "
            "ORDER BY created_at DESC LIMIT 1",
            (draft["kind"], draft["amount_minor"], draft["category_id"], draft["title"], cutoff),
        ).fetchone()
        return _transaction(row) if row else None

    def insert(self, drafts: list[dict]) -> list[dict]:
        """Validate and insert drafts as one request, all or nothing."""
        if not drafts:
            return []
        for draft in drafts:
            self._validate_draft(draft)
        now = to_iso(utcnow())
        ids: list[str] = []
        for draft in drafts:
            new_id = draft.get("id") or stable_id(TRANSACTION_PREFIX, self._next_seq())
            self._conn.execute(
                "INSERT INTO ledger_transaction "
                "(id, kind_raw, amount_minor, currency_code, occurred_at, category_id, title, merchant, note, "
                "source_raw, client_request_id, created_at, updated_at, agent_id, session_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id, draft["kind"], draft["amount_minor"], draft["currency_code"], draft["occurred_at"],
                    draft["category_id"], draft["title"], draft["merchant"], draft["note"], draft["source"],
                    draft["client_request_id"], now, now, draft["agent_id"], draft["session_id"],
                ),
            )
            ids.append(new_id)
        self._conn.commit()
        return [self.transaction(i) for i in ids]  # type: ignore[misc]

    def insert_imported(self, transaction: dict) -> None:
        """Insert a backup entry verbatim, keeping its id and timestamps."""
        self._conn.execute(
            "INSERT INTO ledger_transaction "
            "(id, kind_raw, amount_minor, currency_code, occurred_at, category_id, title, merchant, note, "
            "source_raw, client_request_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'imported', ?, ?, ?)",
            (
                transaction["id"], transaction["kind"], transaction["amountMinor"], transaction["currencyCode"],
                transaction["occurredAt"], transaction["categoryID"], transaction["title"], transaction["merchant"],
                transaction["note"], transaction["clientRequestID"], transaction["createdAt"], transaction["updatedAt"],
            ),
        )

    def update(self, transaction_id: str, draft: dict) -> dict:
        """Replace every editable field of an entry with the draft.

        The Agent and the session that created the entry are not editable and
        stay as they were.
        """
        current = self.transaction(transaction_id)
        if current is None:
            raise TransactionNotFound
        self._validate_draft(draft)
        self._conn.execute(
            "UPDATE ledger_transaction SET kind_raw = ?, amount_minor = ?, currency_code = ?, occurred_at = ?, "
            "category_id = ?, title = ?, merchant = ?, note = ?, source_raw = ?, "
            "client_request_id = ?, updated_at = ? WHERE id = ?",
            (
                draft["kind"], draft["amount_minor"], draft["currency_code"], draft["occurred_at"],
                draft["category_id"], draft["title"], draft["merchant"], draft["note"], draft["source"],
                draft["client_request_id"],
                to_iso(utcnow()), current["id"],
            ),
        )
        self._conn.commit()
        return self.transaction(transaction_id)  # type: ignore[return-value]

    def delete(self, transaction_id: str) -> None:
        current = self.transaction(transaction_id)
        if current is None:
            raise TransactionNotFound
        self._conn.execute("DELETE FROM ledger_transaction WHERE id = ?", (current["id"],))
        self._conn.commit()

    def clear_transactions(self) -> int:
        """Remove every entry but keep categories and settings."""
        cursor = self._conn.execute("DELETE FROM ledger_transaction")
        self._conn.commit()
        return cursor.rowcount

    def summary(self, start: str, end: str) -> dict:
        """Expense, income and balance over [start, end) in minor units."""
        row = self._conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN kind_raw = 'expense' THEN amount_minor ELSE 0 END), 0) AS expense, "
            "COALESCE(SUM(CASE WHEN kind_raw = 'income' THEN amount_minor ELSE 0 END), 0) AS income "
            "FROM ledger_transaction WHERE occurred_at >= ? AND occurred_at < ?",
            (start, end),
        ).fetchone()
        return {
            "expenseMinor": row["expense"],
            "incomeMinor": row["income"],
            "balanceMinor": row["income"] - row["expense"],
        }

    def category_totals(self, start: str, end: str, kind: str) -> list[tuple[str, int]]:
        """Per-category sums of one kind over [start, end), largest first."""
        rows = self._conn.execute(
            "SELECT category_id, SUM(amount_minor) AS total FROM ledger_transaction "
            "WHERE occurred_at >= ? AND occurred_at < ? AND kind_raw = ? GROUP BY category_id "
            "ORDER BY total DESC, category_id",
            (start, end, kind),
        ).fetchall()
        return [(r["category_id"], r["total"]) for r in rows]

    # --- Settings and counters -----------------------------------------------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self._conn.commit()

    def _validate_draft(self, draft: dict) -> None:
        """The three invariants every stored entry has to satisfy."""
        if draft["amount_minor"] <= 0:
            raise InvalidAmount
        category = self.category(draft["category_id"])
        if category is None or not category["isEnabled"]:
            raise CategoryUnavailable
        if category["kind"] != draft["kind"]:
            raise CategoryKindMismatch

    def _next_seq(self) -> int:
        """Advance the transaction counter inside the caller's transaction."""
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES ('transaction_seq', '1') "
            "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1"
        )
        return int(self._conn.execute("SELECT value FROM settings WHERE key = 'transaction_seq'").fetchone()[0])

    def sync_transaction_seq(self) -> None:
        """Move the counter past the largest local id already in the ledger."""
        largest = 0
        for row in self._conn.execute("SELECT id FROM ledger_transaction"):
            code = short_code(row["id"])
            if code and row["id"].upper().startswith(TRANSACTION_PREFIX):
                largest = max(largest, int(code))
        current = int(self.get_setting("transaction_seq", "0") or 0)
        if largest >= current:
            self.set_setting("transaction_seq", str(largest))

    def storage_bytes(self) -> int:
        """Bytes taken by the database file and its write-ahead log."""
        total = 0
        for suffix in ("", "-wal", "-shm"):
            try:
                total += os.path.getsize(str(self.path) + suffix)
            except OSError:
                continue
        return total

    def commit(self) -> None:
        """Persist the statements of the current transaction."""
        self._conn.commit()

    def rollback(self) -> None:
        """Discard the statements of the current transaction."""
        self._conn.rollback()

    @contextmanager
    def atomic(self):
        """Run several store calls as one unit that other callers cannot split."""
        with self._lock:
            try:
                yield
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def close(self) -> None:
        self._conn.close()


# Every public method runs under the store lock, which keeps multi statement
# operations atomic even when a caller arrives from another thread.
for _name, _member in list(vars(LedgerDB).items()):
    if callable(_member) and not _name.startswith("__") and not isinstance(_member, property):
        setattr(LedgerDB, _name, _locked(_member))
