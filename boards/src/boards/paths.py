"""
Where the app keeps its files.

The panel build and the icon sit next to the sources. The database and the
log go to the data directory, which tests and local development can point
elsewhere so a smoke run never touches the real boards.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent.parent
UI_DIR = APP_ROOT / "ui"
ICON_PATH = APP_ROOT / "icon.png"

_DATA_OVERRIDE = os.environ.get("BOARDS_DATA_DIR")
DATA_DIR = Path(_DATA_OVERRIDE) if _DATA_OVERRIDE else APP_ROOT / "data"
DB_PATH = DATA_DIR / "boards.db"
LOG_PATH = DATA_DIR / "boards.log" if _DATA_OVERRIDE else APP_ROOT / "boards.log"

SOURCE = "boards"
VERSION = "0.1.0"
