"""
Stable identifiers the Agent can copy reliably.

The reference app seeds categories with UUIDs whose tail is a zero padded
counter. Transactions follow the same idea: a server side counter is embedded
in the UUID tail, so a full UUID stays a valid primary key while tools can show
the Agent the short counter instead of a 36 character string.
"""

from __future__ import annotations

CATEGORY_PREFIX = "A1F10000-0000-4000-8000"
TRANSACTION_PREFIX = "A1F20000-0000-4000-8000"

_LOCAL_PREFIXES = (CATEGORY_PREFIX, TRANSACTION_PREFIX)


def stable_id(prefix: str, value: int) -> str:
    """Build one of the stable local identifiers from a counter."""
    return f"{prefix}-{value:012d}"


def short_code(uid: str) -> str | None:
    """The decimal tail when the id follows a stable local pattern, else None."""
    head, sep, tail = uid.rpartition("-")
    if sep and head.upper() in _LOCAL_PREFIXES and len(tail) == 12 and tail.isdigit():
        return str(int(tail))
    return None


def display_id(uid: str) -> str:
    """The identifier as tools print it: short code when available."""
    code = short_code(uid)
    return code if code is not None else uid
