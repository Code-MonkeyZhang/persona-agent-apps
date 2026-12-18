"""
Everything the tools and the panel do with the boards.

The Agent plays the part that decides: it calls a tool with candidate values
and the rules here decide whether the values hold. Nothing from the Agent
reaches a board without passing validation. Whether to ask the user before a
change is the Agent's decision in the conversation, so every write executes
at once.

A write reports three things: the text for the Agent, how the call ended and,
when it reached a board, the cards it touched. The panel uses the last one to
refresh what it shows. The app keeps no log of single calls beyond its own
log file, because the Agent that made the call keeps the conversation.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from . import catalog
from .catalog import (
    BOARD_ORDER, PRIORITY_RANK, Board, Field, resolve_study, resolve_task, task_extra_options, task_status_names,
)
from .db import CardNotFound, Store, from_iso, make_card, to_iso, utcnow
from .github import DIFFICULTY_FIELD, GH_LOGIN, PRIORITY_FIELD, PROJECT_NUMBER, STATUS_FIELD, GitHubClient, GitHubError
from .log import log
from .webtitle import TitleError, fetch_title

# The platform injects both into every Agent App tool call and overwrites
# whatever the model put there. They name the conversation a call came from.
INJECTED_PARAMS = ("agentId", "sessionId")
DUPLICATE_WINDOW_SECONDS = 120
QUERY_LIMIT = 200
QUERY_DEFAULT = 20
# A mirror older than this is synced again before it is read.
SYNC_TTL_SECONDS = 300
# Two panels asking for a sync within this window share one request.
SYNC_SKIP_SECONDS = 10
MAX_NOTE_BYTES = 1024 * 1024
MAX_NOTE_CHARS = 200_000

TOKEN_KEY = "github_token"
META_KEY = "task_fields"
SYNCED_KEY = "task_synced_at"
STALE_KEY = "task_stale"
# The directories that the relative paths of cards are resolved against.
ARTICLES_ROOT_KEY = "articles_root"
STUDY_ROOT_KEY = "study_root"

BOARD_KEYS = ("task", "study", "input", "output")
# What a caller may write for a board besides its key.
BOARD_ALIASES = {"任务": "task", "学习": "study", "内容输入": "input", "内容输出": "output"}
# Words that mean a value is unset.
NONE_WORDS = ("未定", "无", "none", "unset", "null")
EMPTY_STATUS_WORDS = ("无状态", "无status", "none", "unset")

# Stands for a status that the caller did not send.
_UNSET = object()
# Keys of a call that say which card is meant and never hold a value of it.
_ROUTING_KEYS = ("title", "status", "board", "id", "ids", "allow_duplicate")

_WEEKDAYS = "一二三四五六日"


class BoardError(ValueError):
    """A board operation failed with a message meant for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class ToolResult:
    """What a tool tells the Agent, how a write ended and the cards it changed.

    outcome is completed, clarified, no_action or failed for a write tool and
    None for a read tool. change is set only when a board was written to.
    """

    text: str
    outcome: str | None = None
    change: dict | None = None


# --- Time helpers -------------------------------------------------------------


def local_now() -> datetime:
    """The current moment as an aware datetime in the server's local zone."""
    return datetime.now().astimezone()


def _stamp(value: datetime) -> str:
    return value.strftime("%m-%d %H:%M")


def _now_line(now: datetime) -> str:
    return f"当前时间：{now.strftime('%Y-%m-%d %H:%M')} 星期{_WEEKDAYS[now.weekday()]}"


# --- Small argument helpers -----------------------------------------------------


def _clean(value: object) -> str | None:
    """Trim text and turn an empty value into None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def _norm(text: object) -> str:
    """A name folded for comparison: no spaces, underscores or hyphens, lower case."""
    return re.sub(r"[\s_\-]+", "", str(text)).casefold()


def _is_none_word(text: object) -> bool:
    value = _clean(text)
    return value is not None and value.casefold() in NONE_WORDS


def _origin(args: dict) -> dict:
    """The Agent and the session the platform names for this call.

    Both are read from the injected parameters and are stored on the card the
    call creates, one pair per card and never one global value.
    """
    named = {key: args[key] for key in INJECTED_PARAMS if isinstance(args.get(key), str) and args[key]}
    return {"agent_id": named.get("agentId"), "session_id": named.get("sessionId")}


def _url(value: object) -> str:
    """An http or https link, or an error saying it is not one."""
    text = str(value).strip()
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise BoardError(f"链接不是有效的 http 或 https 地址：{text[:60]}")
    return text


def _reveal(path: Path) -> None:
    """Open a folder in the file browser of the desktop the server runs on."""
    opener = "open" if sys.platform == "darwin" else "explorer" if sys.platform == "win32" else "xdg-open"
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _handout_folder(material: Path, card_id: str) -> Path | None:
    """The handout folder of one section, its Original sub folder when it has one."""
    _, _, number = card_id.partition("/")
    course_dir = material / "course"
    try:
        chapter = next((entry for entry in course_dir.iterdir() if entry.name.startswith(f"S{int(number):02d}-")), None)
    except (OSError, ValueError):
        return None
    if chapter is None:
        return None
    original = chapter / "Original"
    return original if original.is_dir() else chapter


# --- Service -------------------------------------------------------------------


class BoardService:
    """Validation and execution for the four boards."""

    def __init__(self, store: Store, client_factory=None, title_fetcher=None) -> None:
        self._store = store
        self._client = client_factory or (lambda token: GitHubClient(token))
        self._sync_lock = threading.Lock()
        # Reads the title of a page from its link. The tests swap it for one that never touches the network.
        self._title = title_fetcher or fetch_title

    @property
    def store(self) -> Store:
        return self._store

    # --- Definitions ----------------------------------------------------------

    def definitions(self) -> dict[str, Board]:
        """The four boards as they are right now, with the options of the mirror filled in."""
        meta = self.task_meta()
        return {
            "task": resolve_task(task_status_names(meta), task_extra_options(meta)),
            "study": resolve_study(self._store.courses()),
            "input": catalog.INPUT,
            "output": catalog.OUTPUT,
        }

    def definition(self, key: object) -> Board:
        """One board by its key or by its name."""
        wanted = _clean(key)
        if wanted is None:
            raise BoardError("缺少看板，board 取 task 任务、study 学习、input 内容输入或 output 内容输出")
        folded = wanted.casefold()
        resolved = folded if folded in BOARD_KEYS else BOARD_ALIASES.get(wanted)
        if resolved not in BOARD_KEYS:
            raise BoardError(f"没有名为「{wanted}」的看板，可用：task 任务、study 学习、input 内容输入、output 内容输出")
        return self.definitions()[resolved]

    def bootstrap(self) -> dict:
        """What the panel needs before it can draw anything."""
        definitions = self.definitions()
        return {
            "now": to_iso(local_now()),
            "boards": [definitions[key].as_json() for key in BOARD_ORDER],
            "task": self.task_state(),
        }

    def task_meta(self) -> dict | None:
        raw = self._store.get_setting(META_KEY)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def task_state(self) -> dict:
        """How the task mirror stands: whether a token exists, when it last synced and whether that failed."""
        return {
            "configured": bool(self._token()),
            "syncedAt": self._store.get_setting(SYNCED_KEY),
            "stale": self._store.get_setting(STALE_KEY) == "1",
            "owner": GH_LOGIN,
            "project": PROJECT_NUMBER,
        }

    def _token(self) -> str | None:
        return self._store.get_setting(TOKEN_KEY) or None

    def save_token(self, token: object) -> dict:
        """Store the GitHub token once GitHub has accepted it."""
        text = _clean(token)
        if text is None:
            raise BoardError("Token 不能为空")
        try:
            login = self._client(text).whoami()
        except GitHubError as error:
            raise BoardError(f"Token 验证失败：{error}") from error
        self._store.set_setting(TOKEN_KEY, text)
        self._store.set_setting(STALE_KEY, "0")
        log("INFO", "github_token_saved")
        return {**self.task_state(), "login": login}

    def clear_token(self) -> dict:
        self._store.delete_setting(TOKEN_KEY)
        return self.task_state()

    # --- Reading --------------------------------------------------------------

    def code(self, board: Board, card: dict) -> str:
        """The code a card is known by. It always carries the prefix of its board."""
        if board.id_kind == "number":
            return f"{board.prefix}#{card['id']}"
        head, _, number = card["id"].partition("/")
        if board.id_kind == "section":
            return f"{head}#S{int(number):02d}"
        repo_field = board.field("repo")
        return f"{catalog.REPO_CODES.get(head, head)}#{number}"

    def board_cards(self, key: object) -> list[dict]:
        """Every card of one board in the order the panel lists them, each with its code."""
        board = self.definition(key)
        return [self._present(board, card) for card in self._ordered(board, self._store.cards(board.key))]

    def card(self, board_key: object, card_id: str) -> dict:
        board = self.definition(board_key)
        card = self._store.card(board.key, card_id)
        if card is None:
            raise CardNotFound
        return self._present(board, card)

    def _present(self, board: Board, card: dict) -> dict:
        return {**card, "code": self.code(board, card)}

    def _ordered(self, board: Board, cards: list[dict]) -> list[dict]:
        """The cards of one board in the order the panel lists them.

        Sections follow their course and number. Issues go by priority, newest
        first within one priority. Cards of the other boards go by priority,
        newest first within one priority, and a finished card by when it was
        finished.
        """
        last = len(PRIORITY_RANK)
        if board.id_kind == "section":
            course_field = board.field("course")
            order = {option.value: index for index, option in enumerate(course_field.options)} if course_field else {}

            def section_key(card: dict) -> tuple[int, int]:
                course, _, number = card["id"].partition("/")
                return order.get(course, len(order)), int(number or 0)

            return sorted(cards, key=section_key)
        if board.id_kind == "issue":
            newest = sorted(cards, key=lambda card: card["fields"].get("number") or 0, reverse=True)
            return sorted(newest, key=lambda card: PRIORITY_RANK.get(card["fields"].get("priority"), last))
        newest = sorted(cards, key=lambda card: card["doneAt"] or card["createdAt"] or "", reverse=True)
        return sorted(
            newest,
            key=lambda card: 0 if card["status"] == board.terminal else PRIORITY_RANK.get(card["fields"].get("priority"), last),
        )

    def _locate(self, board: Board, reference: object) -> tuple[dict | None, str | None]:
        """Find a card by its code or by its id.

        Returns the card, or None and a sentence that says why there is none.
        """
        text = _clean(reference)
        if text is None:
            return None, "缺少编号"
        card_id, problem = self._parse_id(board, text)
        if card_id is None:
            return None, problem
        card = self._store.card(board.key, card_id)
        if card is None:
            return None, f"没有找到 {text}"
        return card, None

    def _parse_id(self, board: Board, text: str) -> tuple[str | None, str | None]:
        """The id behind a code or an id, or None and the reason it cannot be read."""
        folded = text.casefold()
        if board.id_kind == "number":
            head, _, tail = folded.rpartition("#") if "#" in folded else ("", "", folded)
            if head and head not in (board.prefix.casefold(), board.key.casefold()):
                return None, f"编号 {text} 不是看板{board.name}的"
            return (tail, None) if tail.isdigit() else (None, f"看板{board.name}的编号无法识别，形如 {board.prefix}#90")
        if board.id_kind == "section":
            match = re.fullmatch(r"([a-z0-9_\-]+)\s*[#/]\s*s?(\d+)", folded)
            if not match:
                return None, f"看板{board.name}的编号无法识别，要带课程 id，形如 react#S12"
            return f"{match[1]}/{int(match[2])}", None
        repo_field = board.field("repo")
        # A repository is named by its value, its label or its short code name.
        options: dict[str, str] = {}
        for option in repo_field.options if repo_field else ():
            for name in (option.value, option.label or "", catalog.REPO_CODES.get(option.value, "")):
                if name:
                    options[_norm(name)] = option.value
        head, _, tail = folded.rpartition("#") if "#" in folded else folded.rpartition("/")
        if head:
            repo = options.get(_norm(head))
            if repo is None:
                return None, f"编号 {text} 不是看板{board.name}的"
            if tail.isdigit():
                return f"{repo}/{tail}", None
            return None, f"看板{board.name}的编号无法识别，形如 桌面#154"
        # A bare issue number has to name exactly one card, since both repositories count from one.
        if not folded.isdigit():
            return None, f"看板{board.name}的编号无法识别，形如 桌面#154 或 移动#43"
        found = [f"{option.value}/{folded}" for option in repo_field.options if self._store.card(board.key, f"{option.value}/{folded}")]
        if len(found) > 1:
            return None, f"两个仓库都有 #{folded}，请带上仓库名，如 桌面#{folded} 或 移动#{folded}"
        return (found[0] if found else f"desktop/{folded}"), None

    def _resolve_status(self, board: Board, value: object) -> str | None:
        """The stored name of a status, or None for the empty status of a board that has one."""
        labels = "、".join(status.label for status in board.statuses)
        text = _clean(value)
        if text is None or _norm(text) in EMPTY_STATUS_WORDS:
            if board.status(None) is not None:
                return None
            raise BoardError(f"看板{board.name}没有空状态，可用：{labels}")
        wanted = _norm(text)
        for status in board.statuses:
            if status.name is not None and wanted in (_norm(status.name), _norm(status.label)):
                return status.name
        raise BoardError(f"看板{board.name}没有「{text}」这个状态，可用：{labels}")

    def _check_value(self, board: Board, field: Field, value: object):
        """The stored form of one field value, or None when the value is unset."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if field.kind == "enum":
            text = str(value).strip()
            if _is_none_word(text) or _norm(text) == _norm(field.none_label):
                return None
            option = field.option(text)
            if option is None:
                names = "、".join(option.label or option.value for option in field.options) or "还没有可选项"
                raise BoardError(f"看板{board.name}的{field.label}没有「{text}」这个选项，可选：{names}")
            return option.value
        if field.kind in ("text", "path"):
            return str(value).strip() or None
        if field.kind == "url":
            return _url(value)
        if field.kind == "number":
            if isinstance(value, bool):
                raise BoardError(f"{field.label}要是一个非负整数")
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise BoardError(f"{field.label}要是一个非负整数") from None
            if number < 0:
                raise BoardError(f"{field.label}要是一个非负整数")
            return number
        if field.kind == "flag":
            return bool(value)
        raise BoardError(f"看板{board.name}的{field.label}不能修改")

    def _changes(self, board: Board, data: dict, *, strict: bool, creating: bool = False) -> dict:
        """Split what a caller sent into the title and the fields of a card.

        Every key other than the title and the status has to name a field of
        the board, so a value meant for one board never lands on another. A
        field that cannot be edited is an error, except on a new card, where
        a course or a repository is exactly what places the card.
        """
        changes: dict = {}
        if "title" in data and board.external:
            raise BoardError(f"看板{board.name}的标题和正文在 GitHub 上改")
        title = _clean(data.get("title"))
        if "title" in data and title is not None:
            changes["title"] = title
        for key, value in data.items():
            if key in _ROUTING_KEYS or key in INJECTED_PARAMS:
                continue
            field = board.field(key)
            if field is None:
                if strict:
                    raise BoardError(f"看板{board.name}没有 {key} 这个字段")
                continue
            if not field.editable and not creating:
                raise BoardError(f"看板{board.name}的{field.label}不能在这里改")
            changes[key] = self._check_value(board, field, value)
        return changes

    # --- Writing to the local boards -------------------------------------------

    def create(self, board_key: object, data: dict, *, source: str = "manual", strict: bool = False, origin: dict | None = None) -> dict:
        """Add one card to a board, at the start of its swipe line."""
        board = self.definition(board_key)
        if not board.can_add:
            raise BoardError(f"看板{board.name}是 GitHub Project 的镜像，卡片在 GitHub 上增删")
        title = _clean(data.get("title"))
        if title is None:
            raise BoardError("请输入标题")
        changes = self._changes(board, data, strict=strict, creating=True)
        # Every field of the board gets a key, so a card always has the same shape.
        fields = {field.key: None for field in board.fields if field.key not in ("title", "body")}
        fields.update({key: value for key, value in changes.items() if key not in ("title", "body")})
        for field in board.fields:
            if field.required and not fields.get(field.key):
                raise BoardError(f"请选择{field.label}")
        if board.id_kind == "section":
            course = str(fields["course"])
            card_id = f"{course}/{self._store.max_section(course) + 1}"
        else:
            card_id = str(self._store.next_seq(board.key))
        card = make_card(
            board=board.key, id=card_id, title=title, body=changes.get("body"), status=board.mainline[0].name,
            fields=fields, source=source, **(origin or {}),
        )
        return self._present(board, self._store.insert([card])[0])

    def find_duplicate(self, board: Board, changes: dict, within_seconds: int) -> dict | None:
        """A card of the board that already holds what is about to be added.

        A link is compared with every card of the board. A title is compared
        with the cards an Agent added moments ago, because a retried tool call
        arrives without a shared request id.
        """
        url = changes.get("url")
        title = (changes.get("title") or "").strip().casefold()
        cutoff = to_iso(utcnow() - timedelta(seconds=within_seconds))
        for card in self._store.cards(board.key):
            same_link = bool(url) and card["fields"].get("url") == url
            same_title = bool(title) and card["source"] == "agent" and card["title"].strip().casefold() == title
            if same_link or (same_title and card["createdAt"] >= cutoff):
                return card
        return None

    def patch(self, board_key: object, card_id: str, data: dict, *, strict: bool = False) -> dict:
        """Change the given fields of one card, and its status when one is sent.

        Nothing is written and nothing is sent to GitHub when every value
        already matches the card. A board that mirrors GitHub is written
        there first, so a failed write leaves the mirror as it was.
        """
        board = self.definition(board_key)
        card = self._store.card(board.key, card_id)
        if card is None:
            raise CardNotFound
        changes = self._changes(board, data, strict=strict)
        status = self._resolve_status(board, data["status"]) if "status" in data else _UNSET
        column_changes = {
            key: value for key, value in changes.items() if key in ("title", "body") and value != (card[key] or None)
        }
        field_changes = {
            key: value for key, value in changes.items() if key not in ("title", "body") and value != card["fields"].get(key)
        }
        if not column_changes and not field_changes and status is _UNSET:
            return self._present(board, card)
        if board.external:
            self._write_remote(board, card, status, field_changes)
        stored: dict = {**column_changes, "fields": {**card["fields"], **field_changes}}
        if status is not _UNSET:
            stored["status"] = status
            if board.terminal:
                finished = status == board.terminal
                stored["doneAt"] = (card["doneAt"] or to_iso(utcnow())) if finished else None
        return self._present(board, self._store.update(board.key, card["id"], stored))

    def move(self, board_key: object, references: list, status: object) -> tuple[list[dict], list[str], list[str]]:
        """Move cards to one status. Returns the cards moved, the codes already there and the failures."""
        board = self.definition(board_key)
        target = self._resolve_status(board, status)
        moved: list[dict] = []
        skipped: list[str] = []
        failed: list[str] = []
        for reference in references:
            card, problem = self._locate(board, reference)
            if card is None:
                failed.append(str(problem))
                continue
            if card["status"] == target:
                skipped.append(self.code(board, card))
                continue
            try:
                moved.append(self.patch(board.key, card["id"], {"status": target}))
            except (BoardError, CardNotFound) as error:
                failed.append(f"{self.code(board, card)} {error}")
        return moved, skipped, failed

    def remove(self, board_key: object, card_id: str) -> dict:
        """Delete one card and return it as it was."""
        board = self.definition(board_key)
        if not board.can_delete:
            raise BoardError(f"看板{board.name}是 GitHub Project 的镜像，卡片在 GitHub 上增删")
        return self._present(board, self._store.delete(board.key, card_id))

    # --- The GitHub mirror ------------------------------------------------------

    def _write_remote(self, board: Board, card: dict, status, field_changes: dict) -> None:
        """Send a change to the Project first. The mirror is only written once GitHub has it."""
        meta = self.task_meta()
        token = self._token()
        item_id = card["fields"].get("itemId")
        if meta is None or not item_id:
            raise BoardError("任务看板还没有同步过，先同步再改")
        if not token:
            raise BoardError("还没有录入 GitHub Token")
        client = self._client(token)
        try:
            if status is not _UNSET and status != card["status"]:
                self._write_field(client, meta, item_id, STATUS_FIELD, status)
            for key, name in (("difficulty", DIFFICULTY_FIELD), ("priority", PRIORITY_FIELD)):
                if key in field_changes:
                    self._write_field(client, meta, item_id, name, field_changes[key])
        except GitHubError as error:
            log("WARN", "task_write_failed", item=item_id, error=str(error))
            raise BoardError(f"写回 GitHub 失败：{error}") from error

    def _write_field(self, client, meta: dict, item_id: str, field_name: str, value: str | None) -> None:
        field = meta["fields"].get(field_name)
        if field is None:
            raise BoardError(f"GitHub Project 上没有「{field_name}」字段")
        if value is None:
            client.clear_option(meta["projectId"], item_id, field["id"])
            return
        option_id = field["options"].get(value)
        if option_id is None:
            raise BoardError(f"GitHub Project 的「{field_name}」没有「{value}」这个选项，先同步一次再试")
        client.set_option(meta["projectId"], item_id, field["id"], option_id)

    def sync_tasks(self, force: bool = False) -> dict:
        """Replace the task mirror with what the Project holds right now.

        A sync that finished moments ago is answered without a new request
        unless force is set. A failed sync leaves the old mirror in place and
        marks it stale, so the panel can tell that it is showing data from an
        earlier moment.
        """
        with self._sync_lock:
            token = self._token()
            if not token:
                raise BoardError("还没有录入 GitHub Token")
            if not force:
                recent = from_iso(self._store.get_setting(SYNCED_KEY))
                if recent is not None and (utcnow() - recent).total_seconds() < SYNC_SKIP_SECONDS:
                    return {"syncedAt": to_iso(recent), "count": len(self._store.cards("task")), "skipped": True}
            try:
                data = self._client(token).fetch()
            except GitHubError as error:
                self._store.set_setting(STALE_KEY, "1")
                log("WARN", "task_sync_failed", error=str(error))
                raise BoardError(f"同步 GitHub 失败：{error}") from error
            missing = [name for name in (STATUS_FIELD, DIFFICULTY_FIELD, PRIORITY_FIELD) if name not in data["fields"]]
            if missing:
                raise BoardError(f"GitHub Project 缺少「{missing[0]}」单选字段")
            now = to_iso(utcnow())
            known = set(data["fields"][STATUS_FIELD]["order"])
            cards = [self._mirror_card(item, known, now) for item in data["items"] if item["state"] == "OPEN"]
            meta = {
                "projectId": data["projectId"],
                "fields": {name: data["fields"][name] for name in (STATUS_FIELD, DIFFICULTY_FIELD, PRIORITY_FIELD)},
            }
            self._store.replace("task", cards, {
                META_KEY: json.dumps(meta, ensure_ascii=False), SYNCED_KEY: now, STALE_KEY: "0",
            })
            log("INFO", "task_synced", cards=len(cards))
            return {"syncedAt": now, "count": len(cards)}

    def _mirror_card(self, item: dict, known: set[str], now: str) -> dict:
        """One open issue of the Project as a card of the task board.

        A Status value that is no longer among the options counts as none,
        which is how GitHub itself treats the leftover of a deleted option.
        """
        repo = "mobile" if "mobile" in item["repoName"] else "desktop"
        created = from_iso(item["createdAt"])
        status = item["values"].get(STATUS_FIELD)
        return make_card(
            board="task", id=f"{repo}/{item['number']}", title=item["title"], body=item["body"],
            status=status if status in known else None,
            fields={
                "repo": repo, "number": item["number"], "itemId": item["itemId"], "repoName": item["repoName"],
                "url": item["url"], "labels": item["labels"], "difficulty": item["values"].get(DIFFICULTY_FIELD),
                "priority": item["values"].get(PRIORITY_FIELD), "state": item["state"],
            },
            source="synced", created_at=to_iso(created) if created else now, updated_at=now,
        )

    def ensure_fresh(self) -> None:
        """Sync the task mirror when it is older than the TTL and a token is set.

        A failed sync stays silent here. The mirror keeps its stale mark and
        the reader works with what it has.
        """
        synced = from_iso(self._store.get_setting(SYNCED_KEY))
        if synced is not None and (utcnow() - synced).total_seconds() < SYNC_TTL_SECONDS:
            return
        if not self._token():
            return
        try:
            self.sync_tasks()
        except BoardError:
            pass

    # --- Local files ------------------------------------------------------------

    def read_note(self, board_key: object, card_id: str) -> dict:
        """The text of the local file a card points at, read as plain text."""
        board = self.definition(board_key)
        card = self._store.card(board.key, card_id)
        if card is None:
            raise CardNotFound
        link = card["fields"].get("link")
        if not link:
            raise BoardError("这张卡片没有关联本地文件")
        target = self._local_file(board, link)
        if target is None:
            if self._exists(board, link):
                raise BoardError("这是一个文件夹，面板里只能读文本文件")
            raise BoardError("找不到这个文件")
        text = target.read_text(encoding="utf-8", errors="replace")
        return {"name": target.name, "path": str(target), "content": text[:MAX_NOTE_CHARS], "truncated": len(text) > MAX_NOTE_CHARS}

    def _local_file(self, board: Board, link: str) -> Path | None:
        """The file a card points at, or None when it cannot be read.

        A relative path is resolved against the root that belongs to the
        board and has to stay inside it. A hidden segment is refused either
        way, and so is anything that is not a small regular file.
        """
        relative = Path(link.strip())
        if any(part.startswith(".") for part in relative.parts):
            return None
        if relative.is_absolute():
            target = relative
        else:
            root = self._store.get_setting(STUDY_ROOT_KEY if board.key == "study" else ARTICLES_ROOT_KEY)
            if not root:
                return None
            base = Path(root).resolve()
            target = (base / relative).resolve()
            if not target.is_relative_to(base):
                return None
        try:
            if not target.is_file() or target.stat().st_size > MAX_NOTE_BYTES:
                return None
        except OSError:
            return None
        return target

    def _exists(self, board: Board, link: str) -> bool:
        """Whether the path of a card points at anything at all, file or folder."""
        relative = Path(link.strip())
        if relative.is_absolute():
            return relative.exists()
        root = self._store.get_setting(STUDY_ROOT_KEY if board.key == "study" else ARTICLES_ROOT_KEY)
        return bool(root) and (Path(root) / relative).exists()

    def open_folder(self, card_id: str, kind: object) -> dict:
        """Open the handout folder or the code folder of one section in the file browser."""
        wanted = _clean(kind)
        if wanted not in ("transcripts", "code"):
            raise BoardError("kind 取 transcripts 或 code")
        card = self._store.card("study", card_id)
        if card is None:
            raise CardNotFound
        course = next((item for item in self._store.courses() if item["id"] == card["fields"].get("course")), None)
        if course is None or not course["data"].get("material"):
            raise BoardError("这门课没有配置资料目录")
        material = Path(course["data"]["material"])
        if not material.is_absolute():
            root = self._store.get_setting(STUDY_ROOT_KEY)
            if not root:
                raise BoardError("还没有设置学习资料的根目录")
            material = Path(root) / material
        if wanted == "code":
            code = str(card["fields"].get("code") or "")
            # A code folder is one directory named by the section, never a path.
            if not re.fullmatch(r"[\w\-]+", code):
                raise BoardError("这一章没有代码目录")
            target = material / str(course["data"].get("codeRoot") or "") / code
        else:
            target = _handout_folder(material, card["id"])
        if target is None or not target.is_dir():
            raise BoardError("找不到这个目录")
        _reveal(target)
        return {"path": str(target)}

    def fetch_title(self, board_key: object, card_id: str) -> dict:
        """Read the title of the page a card points at and make it the title of the card."""
        board = self.definition(board_key)
        card = self._store.card(board.key, card_id)
        if card is None:
            raise CardNotFound
        if board.external:
            raise BoardError(f"看板{board.name}的标题在 GitHub 上改")
        url = card["fields"].get("url")
        if not url:
            raise BoardError("这张卡片没有内容地址")
        try:
            title = self._title(url)
        except TitleError as error:
            raise BoardError(f"没能从链接读到标题：{error}") from error
        if title == card["title"]:
            return self._present(board, card)
        log("INFO", "title_fetched", board=board.key, id=card["id"])
        return self.patch(board.key, card["id"], {"title": title})

    # --- Agent tools -----------------------------------------------------------

    def tool_add(self, args: dict) -> ToolResult:
        """Add one card at once, unless the board already holds the same one.

        A card of the input board may arrive with a link and no title. The
        title is then read from the page the link points at, and the Agent
        is asked for one when the page does not name itself.
        """
        ask_for_title = ToolResult("缺少标题，暂未加入。请向用户追问这张卡片的标题是什么。", "clarified")
        try:
            board = self.definition(args.get("board"))
            if not board.can_add:
                raise BoardError(f"看板{board.name}是 GitHub Project 的镜像，卡片在 GitHub 上增删")
            # Only the input board takes a link, and only a link can stand in for a title.
            if _clean(args.get("title")) is None and not (board.key == "input" and _clean(args.get("url"))):
                return ask_for_title
            changes = self._changes(board, args, strict=True, creating=True)
        except BoardError as error:
            return ToolResult(f"没有加入：{error}", "failed")
        duplicate = None if args.get("allow_duplicate") else self.find_duplicate(board, changes, DUPLICATE_WINDOW_SECONDS)
        if duplicate is not None:
            return ToolResult(
                f"看板里已经有这一条：[{self.code(board, duplicate)}] {duplicate['title']}，没有重复加入。"
                "用户确实要再加一条时带上 allow_duplicate=true 重新调用。", "no_action",
            )
        if _clean(args.get("title")) is None:
            try:
                args = {**args, "title": self._title(changes["url"])}
            except TitleError as error:
                log("WARN", "title_unreadable", error=str(error))
                return ToolResult(
                    f"没能从这个链接读到标题，暂未加入。请向用户追问这张卡片的标题是什么。", "clarified",
                )
        try:
            card = self.create(board.key, args, source="agent", strict=True, origin=_origin(args))
        except BoardError as error:
            return ToolResult(f"没有加入：{error}", "failed")
        return ToolResult(f"已加入 [{card['code']}] {card['title']}，{self._describe(board, card)}", "completed",
                          self._change("create", board, [card]))

    def tool_move(self, args: dict) -> ToolResult:
        """Move one or more cards to one status, each at once."""
        try:
            board = self.definition(args.get("board"))
            references = args.get("ids")
            if isinstance(references, (str, int)):
                references = [references]
            if not isinstance(references, list) or not references:
                return ToolResult("ids 要填一个或多个编号，来自 board_query 返回里每条前面的 [编号]。", "failed")
            target = self._resolve_status(board, args.get("status"))
            moved, skipped, failed = self.move(board.key, references, target)
        except BoardError as error:
            return ToolResult(f"没有移动：{error}", "failed")
        parts = []
        if moved:
            parts.append(f"已把 {len(moved)} 张卡片移到「{board.status_label(target)}」：" + "、".join(f"[{card['code']}]" for card in moved))
        if skipped:
            parts.append(f"已经在「{board.status_label(target)}」：" + "、".join(f"[{code}]" for code in skipped))
        if failed:
            parts.append("没有移动：" + "；".join(failed))
        outcome = "completed" if moved else "failed" if failed and not skipped else "no_action"
        return ToolResult("。".join(parts) + "。", outcome, self._change("move", board, moved) if moved else None)

    def tool_update(self, args: dict) -> ToolResult:
        """Change the given fields of one card at once."""
        try:
            board = self.definition(args.get("board"))
            card, problem = self._locate(board, args.get("id"))
            if card is None:
                return ToolResult(f"{problem}。请先用 board_query 查询，并使用返回里每条前面的 [编号]。", "failed")
            updated = self.patch(board.key, card["id"], args, strict=True)
        except BoardError as error:
            return ToolResult(f"没有修改：{error}", "failed")
        diffs = self._diff(board, card, updated)
        code = self.code(board, updated)
        if not diffs:
            return ToolResult(f"[{code}] 这些字段与现有卡片相同，没有修改。", "no_action")
        return ToolResult(f"已修改 [{code}]：" + "，".join(diffs), "completed",
                          self._change("update", board, [updated]))

    def tool_delete(self, args: dict) -> ToolResult:
        """Delete one card at once. Asking the user first is the Agent's job in the conversation."""
        try:
            board = self.definition(args.get("board"))
            card, problem = self._locate(board, args.get("id"))
            if card is None:
                return ToolResult(f"{problem}。请先用 board_query 查询，并使用返回里每条前面的 [编号]。", "failed")
            removed = self.remove(board.key, card["id"])
        except BoardError as error:
            return ToolResult(f"没有删除：{error}", "failed")
        return ToolResult(f"已删除 [{removed['code']}] {removed['title']}。", "completed",
                          self._change("delete", board, [removed]))

    def tool_query(self, args: dict) -> str:
        """List cards by board and filters, every line starting with its code."""
        now = local_now()
        try:
            boards = [self.definition(args.get("board"))] if args.get("board") is not None else [
                self.definitions()[key] for key in BOARD_ORDER
            ]
        except BoardError as error:
            return str(error)
        keyword = (_clean(args.get("keyword")) or "").casefold()
        tag = _clean(args.get("tag"))
        priority = _clean(args.get("priority"))
        try:
            limit = QUERY_DEFAULT if args.get("limit") is None or isinstance(args.get("limit"), bool) else max(
                0, min(int(args["limit"]), QUERY_LIMIT)
            )
        except (TypeError, ValueError):
            limit = QUERY_DEFAULT
        # Several boards share the limit, so one board cannot use all the lines.
        share = max(1, limit // len(boards))

        blocks: list[str] = []
        for board in boards:
            status = _UNSET
            if args.get("status") is not None:
                try:
                    status = self._resolve_status(board, args.get("status"))
                except BoardError as error:
                    if len(boards) == 1:
                        return str(error)
                    continue
            selected = [
                card for card in self._ordered(board, self._store.cards(board.key))
                if self._matches(board, card, status, tag, priority, keyword)
            ]
            label = f"{board.name}（{board.key}）"
            if not selected:
                blocks.append(f"{label}：没有符合条件的卡片。")
                continue
            head = f"{label}共 {len(selected)} 条"
            lines = [head + (f"，显示前 {min(len(selected), share)} 条：" if len(selected) > share else "：")]
            lines.extend(f"[{self.code(board, card)}] {card['title']}（{self._describe(board, card)}）" for card in selected[:share])
            blocks.append("\n".join(lines))
        if not blocks:
            return "没有找到符合条件的卡片。\n" + _now_line(now)
        return "\n".join(blocks) + f"\n{_now_line(now)}"

    def tool_list(self, args: dict) -> str:
        """Every board with the count of cards in each of its statuses."""
        now = local_now()
        definitions = self.definitions()
        lines = ["四个看板："]
        for key in BOARD_ORDER:
            board = definitions[key]
            cards = self._store.cards(board.key)
            counts = {status.label: 0 for status in board.statuses}
            for card in cards:
                status = board.status(card["status"])
                counts[status.label if status else (card["status"] or "未知")] = counts.get(
                    status.label if status else (card["status"] or "未知"), 0
                ) + 1
            lines.append(
                f"{board.name}（{board.key}）：" + "，".join(f"{label} {count}" for label, count in counts.items())
                + "。" + self._id_hint(board) + self._unset_hint(board, cards)
            )
        lines.append(self._task_line(self.task_state()))
        return "\n".join(lines) + f"\n{_now_line(now)}"

    def _task_line(self, state: dict) -> str:
        """One sentence on how the task mirror stands, for the Agent to know how fresh it is."""
        if not state["configured"]:
            return "任务看板还没有录入 GitHub Token，读不到 GitHub 上的数据。"
        if not state["syncedAt"]:
            return "任务看板还没有同步过。"
        moment = from_iso(state["syncedAt"])
        when = moment.astimezone().strftime("%m-%d %H:%M") if moment else state["syncedAt"]
        return f"任务看板上次同步于 {when}" + ("，上一次同步失败，显示的是旧数据。" if state["stale"] else "。")

    def _matches(self, board: Board, card: dict, status, tag: str | None, priority: str | None, keyword: str) -> bool:
        if status is not _UNSET and card["status"] != status:
            return False
        fields = card["fields"]
        if priority is not None:
            unset = _is_none_word(priority)
            if unset == bool(fields.get("priority")):
                return False
            if not unset and str(fields.get("priority")).casefold() != priority.casefold():
                return False
        values = self._tag_values(board, card)
        if tag is not None:
            if _is_none_word(tag):
                # A card counts as untagged when one of its triage fields has no value.
                if all(card["fields"].get(field.key) for field in board.fields if self._counts_as_tag(field)):
                    return False
            elif tag.casefold() not in {value.casefold() for value in values}:
                return False
        if keyword:
            haystack = " ".join([card["title"] or "", card.get("body") or "", *values]).casefold()
            if keyword not in haystack:
                return False
        return True

    def _counts_as_tag(self, field: Field) -> bool:
        return field.kind == "enum" and field.editable

    def _tag_values(self, board: Board, card: dict) -> list[str]:
        """The values a card is known by besides its title: every enum value and the labels of an issue."""
        values = []
        for field in board.fields:
            if field.kind != "enum":
                continue
            value = card["fields"].get(field.key)
            if value is not None:
                values.append(self._shown(field, value))
        values.extend(card["fields"].get("labels") or [])
        return values

    def _describe(self, board: Board, card: dict) -> str:
        """The status and the set values of a card, as one comma separated line."""
        parts = [board.status_label(card["status"])]
        for field in board.fields:
            if field.kind == "enum" and field.editable and card["fields"].get(field.key) is not None:
                parts.append(self._shown(field, card["fields"][field.key]))
        return "，".join(parts)

    def _diff(self, board: Board, before: dict, after: dict) -> list[str]:
        """Human readable differences between a card before and after a change."""
        diffs = []
        if before["title"] != after["title"]:
            diffs.append("标题已更新")
        if before["body"] != after["body"]:
            diffs.append(f"{board.field('body').label if board.field('body') else '正文'}已更新")
        for field in board.fields:
            if field.key in ("title", "body"):
                continue
            old, new = before["fields"].get(field.key), after["fields"].get(field.key)
            if old != new:
                diffs.append(f"{field.label} {self._shown(field, old) or field.none_label} → {self._shown(field, new) or field.none_label}")
        return diffs

    def _shown(self, field: Field, value: object) -> str:
        """The label of a value as a person reads it."""
        if value is None:
            return ""
        option = field.option(value) if field.kind == "enum" and isinstance(value, str) else None
        return option.label if option and option.label else str(value)

    def _change(self, action: str, board: Board, cards: list[dict]) -> dict:
        return {"action": action, "board": board.key, "ids": [card["id"] for card in cards]}

    def _id_hint(self, board: Board) -> str:
        if board.id_kind == "number":
            return f"编号形如 {board.prefix}#90。"
        if board.id_kind == "section":
            return "编号是课程 id 加章节号，形如 react#S12。"
        return "编号是仓库名加 issue 号，形如 桌面#154、移动#43。"

    def _unset_hint(self, board: Board, cards: list[dict]) -> str:
        """How many cards still lack a value in each field that can be triaged."""
        parts = []
        for field in board.fields:
            if not self._counts_as_tag(field):
                continue
            missing = sum(1 for card in cards if not card["fields"].get(field.key))
            if missing:
                parts.append(f"{field.label}未定 {missing}")
        return "其中" + "，".join(parts) + "。" if parts else ""
