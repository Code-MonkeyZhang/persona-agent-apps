"""
Moving the three local boards in from their old web pages, and back out.

Each old board kept one data.json file under git. An import copies what those
files hold into the database once, keeping the ids and the times, and leaves
the files alone. Running it again only adds what is not there yet. An export
writes the same three shapes back, so the database can always return to a
file that git can track.

A path stored on a card stays relative to the folder it was always relative
to. The import notes that folder in the settings, which is what the server
resolves the path against later.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import catalog
from .db import Store, from_iso, make_card, to_iso, utcnow
from .paths import DB_PATH
from .service import ARTICLES_ROOT_KEY, STUDY_ROOT_KEY

# The data versions the old pages wrote.
INPUT_VERSION = 3
STUDY_VERSION = 5

_COURSE_KEYS = ("label", "title", "instructor", "platform", "url", "material", "codeRoot")


def _iso(value: object) -> str | None:
    """A timestamp of an old file in the stored form, or None."""
    moment = from_iso(value) if isinstance(value, str) else None
    return to_iso(moment) if moment else None


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


def _one_of(value: object, allowed: set, fallback) -> object:
    """A value only when the board knows it, otherwise the fallback."""
    return value if value in allowed else fallback


def _sync_counter(store: Store, board: str, next_id: object, cards: list[dict]) -> None:
    """Move the card counter past the largest id of the old board.

    The counter holds the last id handed out, while the old board stored the
    id it would hand out next.
    """
    largest = max((int(card["id"]) for card in cards), default=0)
    declared = next_id if isinstance(next_id, int) and not isinstance(next_id, bool) else 0
    store.sync_seq(board, max(largest, declared - 1))


# --- Import -------------------------------------------------------------------


def import_input(store: Store, data: dict) -> int:
    """Copy the cards of the old consumption board in. Returns how many were new."""
    types = {option.value for option in catalog.TYPES}
    topics = {option.value for option in catalog.TOPICS}
    priorities = {option.value for option in catalog.PRIORITIES}
    statuses = {status.name for status in catalog.INPUT.statuses}
    now = to_iso(utcnow())
    cards = []
    for item in data.get("items") or []:
        number = str(item.get("id") or "").strip()
        if not number.isdigit():
            continue
        status = _one_of(item.get("status"), statuses, "存货")
        cards.append(make_card(
            board="input", id=number, title=str(item.get("title") or "").strip() or "未命名",
            body=item.get("body") or None, status=status,
            fields={
                "type": _one_of(item.get("type"), types, None),
                "topic": _one_of(item.get("topic"), topics, None),
                "priority": _one_of(item.get("priority"), priorities, None),
                "url": item.get("url") or None,
                "link": item.get("link") or None,
            },
            source="imported", created_at=_iso(item.get("createdAt")) or now,
            done_at=_iso(item.get("consumedAt")) if status == "已消费" else None,
        ))
    _sync_counter(store, "input", data.get("nextId"), cards)
    return store.insert_missing(cards)


def import_output(store: Store, data: dict) -> int:
    """Copy the cards of the old promotion board in. A card without a status keeps having none."""
    difficulties = {option.value for option in catalog.DIFFICULTIES}
    priorities = {option.value for option in catalog.PRIORITIES}
    statuses = {status.name for status in catalog.OUTPUT.statuses}
    now = to_iso(utcnow())
    cards = []
    for item in data.get("items") or []:
        number = str(item.get("id") or "").strip()
        if not number.isdigit():
            continue
        cards.append(make_card(
            board="output", id=number, title=str(item.get("title") or "").strip() or "未命名",
            body=item.get("body") or None, status=_one_of(item.get("status"), statuses, None),
            fields={
                "difficulty": _one_of(item.get("difficulty"), difficulties, None),
                "priority": _one_of(item.get("priority"), priorities, None),
                "link": item.get("link") or None,
            },
            source="imported", created_at=_iso(item.get("createdAt")) or now,
        ))
    _sync_counter(store, "output", data.get("nextId"), cards)
    return store.insert_missing(cards)


def import_study(store: Store, data: dict) -> int:
    """Copy the courses and sections of the old study board in. Returns how many sections were new."""
    values = {option.value for option in catalog.VALUES}
    statuses = {status.name for status in catalog.STUDY.statuses}
    now = to_iso(utcnow())
    courses: list[dict] = []
    cards: list[dict] = []
    for course in data.get("courses") or []:
        course_id = str(course.get("id") or "").strip()
        if not course_id:
            continue
        courses.append({"id": course_id, "data": {key: course.get(key) for key in _COURSE_KEYS}})
        for section in course.get("sections") or []:
            number = str(section.get("id") or "").strip()
            if not number.isdigit():
                continue
            cards.append(make_card(
                board="study", id=f"{course_id}/{int(number)}", title=str(section.get("title") or "").strip() or "未命名",
                body=section.get("note") or None, status=_one_of(section.get("status"), statuses, "未开始"),
                fields={
                    "course": course_id, "lectures": _count(section.get("lectures")), "minutes": _count(section.get("minutes")),
                    "optional": bool(section.get("optional")), "value": _one_of(section.get("value"), values, None),
                    "target": section.get("target") or None, "code": section.get("code") or None,
                },
                source="imported", created_at=now, done_at=_iso(section.get("doneAt")),
            ))
    # A course the file does not list stays, because cards may still point at it.
    listed = {course["id"] for course in courses}
    kept = [course for course in store.courses() if course["id"] not in listed]
    store.save_courses([*courses, *kept])
    return store.insert_missing(cards)


def import_package(store: Store, package: dict, roots: dict[str, str] | None = None) -> dict[str, int]:
    """Import every board of a package. Returns how many cards each board gained.

    roots names the folders that relative paths resolve against. A root is
    only stored when the settings do not hold one yet.
    """
    added = {
        "input": import_input(store, package["input"]) if package.get("input") else 0,
        "output": import_output(store, package["output"]) if package.get("output") else 0,
        "study": import_study(store, package["study"]) if package.get("study") else 0,
    }
    for key, setting in (("articles_root", ARTICLES_ROOT_KEY), ("study_root", STUDY_ROOT_KEY)):
        if (roots or {}).get(key) and not store.get_setting(setting):
            store.set_setting(setting, roots[key])  # type: ignore[index]
    return added


# --- Export -------------------------------------------------------------------


def export_package(store: Store) -> dict:
    """The three local boards in the shape of their old data.json files."""
    return {"savedAt": to_iso(utcnow()), "input": _export_input(store), "output": _export_output(store), "study": _export_study(store)}


def _numbered(cards: list[dict]) -> list[dict]:
    return sorted(cards, key=lambda card: int(card["id"]))


def _export_input(store: Store) -> dict:
    items = [{
        "id": card["id"], "title": card["title"], "body": card["body"] or "",
        **{key: card["fields"].get(key) for key in ("type", "topic", "priority", "url", "link")},
        "status": card["status"], "createdAt": card["createdAt"], "consumedAt": card["doneAt"],
    } for card in _numbered(store.cards("input"))]
    largest = max((int(card["id"]) for card in items), default=0)
    return {"savedAt": to_iso(utcnow()), "version": INPUT_VERSION, "nextId": largest + 1, "items": items}


def _export_output(store: Store) -> dict:
    items = [{
        "id": card["id"], "title": card["title"], "body": card["body"] or "",
        "difficulty": card["fields"].get("difficulty"), "priority": card["fields"].get("priority"),
        "status": card["status"], "link": card["fields"].get("link"), "createdAt": card["createdAt"],
    } for card in _numbered(store.cards("output"))]
    largest = max((int(card["id"]) for card in items), default=0)
    return {"savedAt": to_iso(utcnow()), "nextId": largest + 1, "items": items}


def _export_study(store: Store) -> dict:
    sections: dict[str, list[dict]] = {}
    for card in store.cards("study"):
        course_id, _, number = card["id"].partition("/")
        fields = card["fields"]
        sections.setdefault(course_id, []).append({
            "id": int(number), "title": card["title"], "optional": bool(fields.get("optional")),
            "lectures": fields.get("lectures"), "minutes": fields.get("minutes"), "status": card["status"],
            "value": fields.get("value"), "target": fields.get("target"), "note": card["body"] or "",
            "code": fields.get("code"), "doneAt": card["doneAt"],
        })
    courses = [{
        "id": course["id"], **{key: course["data"].get(key) for key in _COURSE_KEYS},
        "sections": sorted(sections.get(course["id"], []), key=lambda section: section["id"]),
    } for course in store.courses()]
    return {"savedAt": to_iso(utcnow()), "version": STUDY_VERSION, "courses": courses}


# --- Command line ---------------------------------------------------------------


def _load(path: str) -> dict | None:
    """One data.json file, None when the place holder stands in for it."""
    if path == "-":
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"读不了 {path}：{error}") from error


def import_main(argv: list[str] | None = None) -> int:
    """Entry point of boards-import."""
    parser = argparse.ArgumentParser(
        prog="boards-import", description="把旧看板的 data.json 迁进看板 App 的数据库。重复运行只补上还没有的卡片。",
    )
    parser.add_argument(
        "files", nargs="+",
        help="三个文件，依次是 消费看板、宣传看板、学习看板的 data.json，用 - 跳过一个。或者一个 boards-export 导出的包。",
    )
    parser.add_argument("--articles-root", help="文章仓的根目录，本地笔记与草稿的相对路径按它解析。默认取消费看板 data.json 的上两级。")
    parser.add_argument("--study-root", help="Study 目录，课程资料目录的相对路径按它解析。默认取学习看板 data.json 的上两级。")
    args = parser.parse_args(argv)

    input_path = study_path = None
    if len(args.files) == 1 and args.files[0] != "-":
        package = _load(args.files[0]) or {}
    elif len(args.files) == 3:
        input_path, study_path = args.files[0], args.files[2]
        package = {"input": _load(args.files[0]), "output": _load(args.files[1]), "study": _load(args.files[2])}
    else:
        parser.error("要么给一个导出的包，要么给三个 data.json 的路径。")

    roots: dict[str, str] = {}
    if args.articles_root:
        roots["articles_root"] = str(Path(args.articles_root).resolve())
    elif input_path and input_path != "-":
        roots["articles_root"] = str(Path(input_path).resolve().parent.parent)
    if args.study_root:
        roots["study_root"] = str(Path(args.study_root).resolve())
    elif study_path and study_path != "-":
        # The old board resolves its material paths against the folder above its own, so the root is two levels up.
        roots["study_root"] = str(Path(study_path).resolve().parent.parent)

    store = Store(DB_PATH)
    added = import_package(store, package, roots)
    store.close()
    print(f"已迁入：内容输入 {added['input']} 条，内容输出 {added['output']} 条，学习 {added['study']} 章。数据库在 {DB_PATH}")
    return 0


def export_main(argv: list[str] | None = None) -> int:
    """Entry point of boards-export."""
    parser = argparse.ArgumentParser(prog="boards-export", description="把看板 App 的三个本地看板导出成旧 data.json 的形状。")
    parser.add_argument("file", help="要写入的 JSON 文件")
    args = parser.parse_args(argv)
    store = Store(DB_PATH)
    package = export_package(store)
    store.close()
    Path(args.file).write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已导出到 {args.file}")
    return 0


if __name__ == "__main__":
    sys.exit(import_main())
