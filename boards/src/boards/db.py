"""
SQLite persistence for the four boards.

Three tables hold everything:
- cards: one row per card of every board, with the fields that differ between
  boards kept as JSON
- courses: the courses whose sections are the cards of the study board
- settings: counters, the GitHub token, the roots of local files and the
  mirror metadata of the task board

The task board mirrors a GitHub Project and is replaced as a whole on every
sync. Between syncs a row of it only changes to keep pace with a write that
was already sent to GitHub.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from .log import log

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
    board       TEXT NOT NULL,
    id          TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT,
    status      TEXT,
    fields      TEXT NOT NULL DEFAULT '{}',
    source      TEXT NOT NULL DEFAULT 'manual',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    done_at     TEXT,
    agent_id    TEXT,
    session_id  TEXT,
    PRIMARY KEY (board, id)
);

CREATE INDEX IF NOT EXISTS idx_cards_board ON cards (board, status);

CREATE TABLE IF NOT EXISTS courses (
    id         TEXT PRIMARY KEY,
    sort_order INTEGER NOT NULL DEFAULT 0,
    data       TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_COLUMNS = ("title", "body", "status", "fields", "source", "created_at", "updated_at", "done_at", "agent_id", "session_id")
# The JSON names of a card mapped onto the columns that hold them.
_TO_COLUMN = dict(zip(
    ("title", "body", "status", "fields", "source", "createdAt", "updatedAt", "doneAt", "agentId", "sessionId"),
    _COLUMNS,
))


# --- Errors -------------------------------------------------------------------


class StoreError(ValueError):
    """A store operation failed with a message meant for the user."""


class CardNotFound(StoreError):
    message = "没有找到这张卡片"


# --- Time helpers -------------------------------------------------------------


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


# --- Row shapes ---------------------------------------------------------------


def make_card(
    *,
    board: str,
    id: str,
    title: str,
    body: str | None = None,
    status: str | None = None,
    fields: dict | None = None,
    source: str = "manual",
    created_at: str | None = None,
    updated_at: str | None = None,
    done_at: str | None = None,
    agent_id: str | None = None,
    session_id: str | None = None,
) -> dict:
    """Build the JSON-friendly shape every insert and update works with.

    agent_id and session_id are only read by an insert. They name the
    conversation that created the card and stay with it from then on.
    """
    now = created_at or to_iso(utcnow())
    return {
        "board": board, "id": id, "title": title, "body": body, "status": status, "fields": fields or {},
        "source": source, "createdAt": now, "updatedAt": updated_at or now, "doneAt": done_at,
        "agentId": agent_id, "sessionId": session_id,
    }


def _card(row: sqlite3.Row) -> dict:
    return {
        "board": row["board"], "id": row["id"], "title": row["title"], "body": row["body"], "status": row["status"],
        "fields": json.loads(row["fields"]), "source": row["source"], "createdAt": row["created_at"],
        "updatedAt": row["updated_at"], "doneAt": row["done_at"], "agentId": row["agent_id"],
        "sessionId": row["session_id"],
    }


# --- Store --------------------------------------------------------------------


def _locked(method):
    """Hold the store lock for a whole method so its statements never interleave.

    The lock is reentrant, so public methods may call each other freely.
    """

    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return guarded


class Store:
    """SQLite-backed board store shared by the MCP and HTTP channels."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self._lock = threading.RLock()
        # The connection may be touched from another thread, so access is
        # serialized by the lock instead of by the thread it was opened on.
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()
        log("INFO", "db_ready", path=str(db_path), schema=self.schema_version)

    @property
    def schema_version(self) -> int:
        return self._conn.execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self) -> None:
        """Bring an empty database up to the current schema."""
        if self.schema_version < 1:
            self._conn.executescript(_SCHEMA)
            self._conn.execute("PRAGMA user_version = 1")
            self._conn.commit()
            log("INFO", "db_migrated", version=1)

    # --- Settings and counters ---------------------------------------------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self._set_setting(key, value)
        self._conn.commit()

    def _set_setting(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def delete_setting(self, key: str) -> None:
        self._conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        self._conn.commit()

    def next_seq(self, board: str) -> int:
        """Advance the card counter of a board and return the number it hands out."""
        key = f"seq:{board}"
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, '1') "
            "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1",
            (key,),
        )
        self._conn.commit()
        return int(self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()[0])

    def sync_seq(self, board: str, minimum: int) -> None:
        """Move the card counter of a board past a number that is already in use."""
        key = f"seq:{board}"
        current = int(self.get_setting(key, "0") or 0)
        if minimum > current:
            self.set_setting(key, str(minimum))

    # --- Cards ---------------------------------------------------------------

    def cards(self, board: str) -> list[dict]:
        """Every card of one board in the order they were stored."""
        rows = self._conn.execute("SELECT * FROM cards WHERE board = ? ORDER BY rowid", (board,)).fetchall()
        return [_card(row) for row in rows]

    def card(self, board: str, card_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM cards WHERE board = ? AND id = ?", (board, card_id)).fetchone()
        return _card(row) if row else None

    def max_section(self, course_id: str) -> int:
        """The largest section number a course holds, 0 when it holds none."""
        prefix = f"{course_id}/"
        largest = 0
        for row in self._conn.execute("SELECT id FROM cards WHERE board = 'study' AND id LIKE ?", (prefix + "%",)):
            tail = row["id"][len(prefix):]
            if tail.isdigit():
                largest = max(largest, int(tail))
        return largest

    def insert(self, cards: list[dict]) -> list[dict]:
        """Insert cards as one request, all or nothing."""
        if not cards:
            return []
        try:
            for card in cards:
                self._insert(card)
            self._conn.commit()
        except sqlite3.Error:
            self._conn.rollback()
            raise
        return [self.card(card["board"], card["id"]) for card in cards]  # type: ignore[misc]

    def _insert(self, card: dict) -> None:
        self._conn.execute(
            "INSERT INTO cards (board, id, title, body, status, fields, source, created_at, updated_at, done_at, "
            "agent_id, session_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                card["board"], card["id"], card["title"], card.get("body"), card.get("status"),
                json.dumps(card.get("fields") or {}, ensure_ascii=False), card.get("source") or "manual",
                card["createdAt"], card["updatedAt"], card.get("doneAt"), card.get("agentId"), card.get("sessionId"),
            ),
        )

    def insert_missing(self, cards: list[dict]) -> int:
        """Insert only the cards whose board and id are not stored yet. Returns how many were added."""
        added = 0
        try:
            for card in cards:
                known = self._conn.execute("SELECT 1 FROM cards WHERE board = ? AND id = ?", (card["board"], card["id"])).fetchone()
                if known:
                    continue
                self._insert(card)
                added += 1
            self._conn.commit()
        except sqlite3.Error:
            self._conn.rollback()
            raise
        return added

    def update(self, board: str, card_id: str, changes: dict) -> dict:
        """Change the given columns of one card and stamp its update time."""
        current = self.card(board, card_id)
        if current is None:
            raise CardNotFound
        stored = {_TO_COLUMN[name]: value for name, value in changes.items() if name in _TO_COLUMN}
        if "fields" in stored:
            stored["fields"] = json.dumps(stored["fields"], ensure_ascii=False)
        stored["updated_at"] = to_iso(utcnow())
        assignments = ", ".join(f"{column} = ?" for column in stored)
        self._conn.execute(
            f"UPDATE cards SET {assignments} WHERE board = ? AND id = ?", (*stored.values(), board, current["id"])
        )
        self._conn.commit()
        return self.card(board, card_id)  # type: ignore[return-value]

    def delete(self, board: str, card_id: str) -> dict:
        """Remove one card and return it as it was."""
        current = self.card(board, card_id)
        if current is None:
            raise CardNotFound
        self._conn.execute("DELETE FROM cards WHERE board = ? AND id = ?", (board, current["id"]))
        self._conn.commit()
        return current

    def replace(self, board: str, cards: list[dict], settings: dict[str, str] | None = None) -> None:
        """Swap every card of one board for new cards, together with its settings, as one unit."""
        try:
            self._conn.execute("DELETE FROM cards WHERE board = ?", (board,))
            for card in cards:
                self._insert(card)
            for key, value in (settings or {}).items():
                self._set_setting(key, value)
            self._conn.commit()
        except sqlite3.Error:
            self._conn.rollback()
            raise

    # --- Courses ---------------------------------------------------------------

    def courses(self) -> list[dict]:
        """The courses of the study board in display order."""
        rows = self._conn.execute("SELECT * FROM courses ORDER BY sort_order, id").fetchall()
        return [{"id": row["id"], "data": json.loads(row["data"])} for row in rows]

    def save_courses(self, courses: list[dict]) -> None:
        """Store the courses in the given order, dropping any course that is not listed."""
        try:
            self._conn.execute("DELETE FROM courses")
            for index, course in enumerate(courses):
                self._conn.execute(
                    "INSERT INTO courses (id, sort_order, data) VALUES (?, ?, ?)",
                    (course["id"], index, json.dumps(course["data"], ensure_ascii=False)),
                )
            self._conn.commit()
        except sqlite3.Error:
            self._conn.rollback()
            raise

    def close(self) -> None:
        self._conn.close()


# Every public method runs under the store lock, which keeps multi statement
# operations atomic even when a caller arrives from another thread.
for _name, _member in list(vars(Store).items()):
    if callable(_member) and not _name.startswith("__") and not isinstance(_member, property):
        setattr(Store, _name, _locked(_member))
