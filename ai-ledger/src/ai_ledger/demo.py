"""Sample entries for the settings page, kept in a ledger of their own."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from .agent import local_now
from .db import LedgerDB, make_draft, to_iso
from .log import log

# Each row is days before today, then kind, minor units, category name and title.
ROWS = [
    (0, "expense", 3200, "餐饮", "午饭"),
    (-1, "expense", 1850, "交通", "回家打车"),
    (-2, "expense", 4600, "餐饮", "好利来熔浆蛋糕"),
    (-4, "expense", 2590, "蔬菜水果", "水果"),
    (-6, "income", 18_000_00, "工资", "本月工资"),
]


def seed(db: LedgerDB) -> int:
    """Insert the sample rows into a freshly created ledger. Returns how many."""
    categories = {(c["kind"], c["name"]): c["id"] for c in db.categories()}
    now = local_now()
    drafts = [
        make_draft(
            kind=kind,
            amount_minor=amount,
            occurred_at=to_iso(now + timedelta(days=offset)),
            category_id=categories[(kind, category)],
            title=title,
            source="manual",
        )
        for offset, kind, amount, category, title in ROWS
    ]
    return len(db.insert(drafts))


class DemoLedger:
    """The throwaway ledger the panel shows while demo data is loaded.

    It lives in a file of its own next to the real ledger, so sample entries
    never mix with real ones. The Agent tools only know the real ledger, so
    they can neither read nor change the demo data.
    """

    def __init__(self, real_path: Path) -> None:
        self.path = real_path.with_name("demo.db")
        self.db: LedgerDB | None = None

    @property
    def active(self) -> bool:
        """Whether the panel is showing demo data right now."""
        return self.db is not None

    def enter(self) -> int:
        """Start from a fresh demo ledger filled with the sample rows."""
        self.discard()
        self.db = LedgerDB(self.path)
        added = seed(self.db)
        log("INFO", "demo_entered", added=added, path=str(self.path))
        return added

    def discard(self) -> None:
        """Drop the demo ledger and delete its files."""
        if self.db is not None:
            log("INFO", "demo_exited", path=str(self.path))
        self.db = None
        for suffix in ("", "-wal", "-shm"):
            Path(f"{self.path}{suffix}").unlink(missing_ok=True)
