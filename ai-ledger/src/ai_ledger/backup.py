"""JSON and CSV backups in the file format of the reference app.

A backup taken by the reference app imports unchanged. Every imported entry is
marked with the imported source, exactly as the reference app does on import.
The confidence and the original words the reference app stored for an entry
have no counterpart here, so an import reads past them and an export leaves
them out.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone

from .db import LedgerDB, to_iso, utcnow
from .money import decimal_string

SCHEMA_VERSION = "1.0"
KINDS = {"expense", "income"}


class BackupError(ValueError):
    """A backup could not be read, with a message meant for the user."""


def _iso_seconds(iso_text: str | None) -> str | None:
    """Second precision UTC, the form the reference app writes."""
    if not iso_text:
        return None
    moment = datetime.fromisoformat(iso_text.replace("Z", "+00:00")).astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def export_json(db: LedgerDB) -> dict:
    """The whole ledger as a backup package dict."""
    return {
        "schema_version": SCHEMA_VERSION,
        "exported_at": _iso_seconds(to_iso(utcnow())),
        "categories": [
            {key: category[key] for key in (
                "id", "kind", "name", "symbolName", "colorHex", "isDefault", "isEnabled", "sortOrder", "aliases",
            )}
            for category in db.categories()
        ],
        "transactions": [
            {
                **{key: item[key] for key in (
                    "id", "kind", "amountMinor", "currencyCode", "categoryID", "title", "merchant", "note",
                    "source", "clientRequestID",
                )},
                **{key: _iso_seconds(item[key]) for key in ("occurredAt", "createdAt", "updatedAt")},
            }
            for item in db.all_transactions()
        ],
    }


def export_csv(db: LedgerDB) -> str:
    """Every entry as a CSV document with a byte order mark, oldest first.

    The header stays unquoted and every value is quoted, the same shape the
    reference app writes.
    """
    names = {category["id"]: category["name"] for category in db.categories()}
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\n")
    for item in reversed(db.all_transactions()):
        writer.writerow([
            item["id"], item["kind"], decimal_string(item["amountMinor"]), item["currencyCode"],
            _iso_seconds(item["occurredAt"]), names.get(item["categoryID"], ""), item["title"],
            item["merchant"] or "", item["note"] or "", item["source"],
        ])
    header = "id,type,amount,currency,occurred_at,category,title,merchant,note,source\n"
    return "\ufeff" + header + buffer.getvalue()


def _moment(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise BackupError("备份包含无效账目")
    try:
        return to_iso(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        raise BackupError(f"备份里的{field}不是有效时间")


def import_json(db: LedgerDB, package: dict) -> int:
    """Merge a backup into the ledger. Returns how many entries were new.

    Categories and entries that already exist by id are left untouched, and
    every imported entry is marked with the imported source.
    """
    if not isinstance(package, dict):
        raise BackupError("备份文件不是有效的 JSON 对象")
    if package.get("schema_version") != SCHEMA_VERSION:
        raise BackupError("备份版本暂不支持")
    categories = package.get("categories") or []
    transactions = package.get("transactions") or []
    if not isinstance(categories, list) or not isinstance(transactions, list):
        raise BackupError("备份文件缺少 categories 或 transactions")
    for item in transactions:
        if not isinstance(item, dict):
            raise BackupError("备份包含无效账目")
        amount = item.get("amountMinor")
        title = str(item.get("title") or "").strip()
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0 or not title:
            raise BackupError("备份包含无效账目")
    supplied = {c.get("id") for c in categories if isinstance(c, dict)}
    if not {t.get("categoryID") for t in transactions} <= supplied:
        raise BackupError("备份缺少账目所引用的分类")

    for record in categories:
        if db.category(record["id"]) is not None:
            continue
        db.save_category(
            record["id"], record["kind"], record["name"], record["symbolName"], record["colorHex"],
            list(record.get("aliases") or []), is_enabled=bool(record.get("isEnabled", True)),
            sort_order=int(record.get("sortOrder", 1000)), is_default=bool(record.get("isDefault", False)),
        )

    now = to_iso(utcnow())
    added = 0
    try:
        with db.atomic():
            for record in transactions:
                if db.transaction(record["id"]) is not None:
                    continue
                db.insert_imported({
                    "id": record["id"],
                    "kind": record["kind"] if record["kind"] in KINDS else "expense",
                    "amountMinor": record["amountMinor"],
                    "currencyCode": record.get("currencyCode") or "CNY",
                    "occurredAt": _moment(record.get("occurredAt"), "账目时间"),
                    "categoryID": record["categoryID"],
                    "title": str(record["title"]).strip(),
                    "merchant": record.get("merchant") or None,
                    "note": record.get("note") or None,
                    "source": "imported",
                    "clientRequestID": record.get("clientRequestID") or None,
                    "createdAt": _moment(record.get("createdAt"), "创建时间") if record.get("createdAt") else now,
                    "updatedAt": _moment(record.get("updatedAt"), "更新时间") if record.get("updatedAt") else now,
                })
                added += 1
            db.sync_transaction_seq()
    except sqlite3.Error:
        raise BackupError("备份导入失败，账本没有改动")
    return added
