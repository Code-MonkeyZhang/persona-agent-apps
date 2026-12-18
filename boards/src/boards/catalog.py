"""
What the four boards look like.

Every board is described once here: its statuses, the fields a card carries,
the color of each value and how its cards are numbered. The Agent tools and
the panel both read this description, so a rule lives in one place.

Three boards keep their cards in the app's own database. The task board is a
mirror of a GitHub Project, so its statuses follow the options defined there
and are filled in from the mirror at run time. The study board takes one
option per course from the courses table the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

# The order of the tabs in the panel.
BOARD_ORDER = ("task", "study", "input", "output")


@dataclass(frozen=True)
class Option:
    """One value of an enum field with the three colors its tag is drawn in."""

    value: str
    # The strong color of a bar or a count.
    color: str
    # The soft background of a tag.
    tint: str
    # The text color of a tag on its tint.
    ink: str
    # The shown name when it differs from the stored value.
    label: str | None = None

    def as_json(self) -> dict:
        return {"value": self.value, "label": self.label or self.value, "color": self.color, "tint": self.tint, "ink": self.ink}


@dataclass(frozen=True)
class Status:
    """One column of a board. A side status is not on the swipe line."""

    # None is the empty status, which is shown under its label.
    name: str | None
    label: str
    color: str
    side: bool = False

    def as_json(self) -> dict:
        return {"name": self.name, "label": self.label, "color": self.color, "side": self.side}


@dataclass(frozen=True)
class Field:
    """A card field: an enum with options, or a text, path, url, number or flag value."""

    key: str
    label: str
    kind: str
    options: tuple[Option, ...] = ()
    required: bool = False
    # Has a filter capsule in the panel.
    filterable: bool = False
    # Has a row of pills in the detail.
    pill: bool = False
    # Can be changed once the card exists.
    editable: bool = True
    # What an unset value is called.
    none_label: str = "未定"

    def option(self, value: str) -> Option | None:
        """The option with this value, or None when the field has no such option."""
        wanted = str(value).strip().casefold()
        for candidate in self.options:
            if candidate.value.casefold() == wanted or (candidate.label or "").casefold() == wanted:
                return candidate
        return None

    def as_json(self) -> dict:
        return {
            "key": self.key, "label": self.label, "kind": self.kind, "required": self.required,
            "filterable": self.filterable, "pill": self.pill, "editable": self.editable, "noneLabel": self.none_label,
            "options": [option.as_json() for option in self.options],
        }


@dataclass(frozen=True)
class Board:
    """One board and everything the tools and the panel need to know about it."""

    key: str
    name: str
    # The fixed prefix of a card code, None when the card carries its own.
    prefix: str | None
    # number, section or issue.
    id_kind: str
    statuses: tuple[Status, ...]
    # The status whose entry stamps the time of completion.
    terminal: str | None
    # The enum field that colors the left bar of a card.
    color_field: str | None
    fields: tuple[Field, ...]
    can_add: bool = True
    can_delete: bool = True
    # The source of truth is elsewhere and the board only mirrors it.
    external: bool = False

    def field(self, key: str) -> Field | None:
        return next((candidate for candidate in self.fields if candidate.key == key), None)

    def status(self, name: str | None) -> Status | None:
        return next((candidate for candidate in self.statuses if candidate.name == name), None)

    @property
    def mainline(self) -> tuple[Status, ...]:
        """The statuses a card walks along when it is swiped."""
        return tuple(candidate for candidate in self.statuses if not candidate.side)

    def neighbor(self, name: str | None, step: int) -> Status | None:
        """The status a swipe leads to, one step along the mainline, or None at either end."""
        line = self.mainline
        index = next((position for position, candidate in enumerate(line) if candidate.name == name), None)
        if index is None or not 0 <= index + step < len(line):
            return None
        return line[index + step]

    def status_label(self, name: str | None) -> str:
        status = self.status(name)
        return status.label if status else (name or "")

    def as_json(self) -> dict:
        return {
            "key": self.key, "name": self.name, "prefix": self.prefix, "idKind": self.id_kind,
            "statuses": [status.as_json() for status in self.statuses], "terminal": self.terminal,
            "colorField": self.color_field, "fields": [field.as_json() for field in self.fields],
            "canAdd": self.can_add, "canDelete": self.can_delete, "external": self.external,
        }


# --- Colors -------------------------------------------------------------------


def _chip(value: str) -> Option:
    """A neutral gray chip."""
    return Option(value, "#52525b", "#f1f1f4", "#52525b")


def _outline(value: str) -> Option:
    """A white chip with an outline, for values that carry no color."""
    return Option(value, "#71717a", "#ffffff", "#3f3f46")


TYPES = (
    Option("视频", "#3b82f6", "#dbeafe", "#1d4ed8"),
    Option("播客", "#a855f7", "#f3e8ff", "#7e22ce"),
    Option("文章", "#f59e0b", "#fef3c7", "#b45309"),
    Option("博客", "#06b6d4", "#ecfeff", "#0e7490"),
    Option("论文", "#f43f5e", "#ffe4e6", "#be123c"),
)
TOPICS = tuple(_outline(topic) for topic in ("技术", "行业", "商业", "人文", "娱乐"))
PRIORITIES = (
    Option("P0", "#1f2937", "#1f2937", "#ffffff"),
    Option("P1", "#4338ca", "#eef2ff", "#4338ca"),
    Option("P2", "#52525b", "#f1f1f4", "#52525b"),
    Option("P3", "#52525b", "#f1f1f4", "#52525b"),
)
DIFFICULTIES = tuple(_chip(level) for level in ("Hard", "Med", "Easy"))
VALUES = (
    Option("最高", "#ef4444", "#fee2e2", "#b91c1c"),
    Option("高", "#f97316", "#ffedd5", "#c2410c"),
    Option("中", "#3b82f6", "#dbeafe", "#1d4ed8"),
    Option("低", "#a1a1aa", "#f1f1f4", "#52525b"),
    Option("无关", "#d4d4d8", "#f4f4f5", "#a1a1aa"),
)
REPOS = (
    Option("desktop", "#14b8a6", "#ccfbf1", "#0f766e", "桌面端"),
    Option("mobile", "#f97316", "#ffedd5", "#c2410c", "移动端"),
)
# The short name of a repository in the code of an issue card.
REPO_CODES = {"desktop": "桌面", "mobile": "移动"}

# Colors of the Status options as the task board has defined them so far.
TASK_STATUS_COLORS = {
    "Backlog": "#a1a1aa",
    "Ready": "#f59e0b",
    "In progress": "#3b82f6",
    "In review": "#8b5cf6",
    "Done": "#16a34a",
}
TASK_DEFAULT_STATUSES = tuple(TASK_STATUS_COLORS)
COURSE_COLORS = {
    "react": ("#06b6d4", "#ecfeff", "#0e7490"),
    "react-native": ("#a855f7", "#f3e8ff", "#7e22ce"),
    "javascript": ("#eab308", "#fef9c3", "#a16207"),
}
# Used in turn for a course or a Status option that has no color of its own yet.
FALLBACK_COLORS = (
    ("#3b82f6", "#dbeafe", "#1d4ed8"),
    ("#f59e0b", "#fef3c7", "#b45309"),
    ("#10b981", "#d1fae5", "#047857"),
    ("#ec4899", "#fce7f3", "#be185d"),
    ("#14b8a6", "#ccfbf1", "#0f766e"),
    ("#8b5cf6", "#ede9fe", "#6d28d9"),
)

# The lower the rank the higher the priority. A card without one sorts last.
PRIORITY_RANK = {option.value: index for index, option in enumerate(PRIORITIES)}


# --- Boards -------------------------------------------------------------------


INPUT = Board(
    key="input", name="内容输入", prefix="输入", id_kind="number",
    statuses=(
        Status("存货", "存货", "#a1a1aa"),
        Status("准备消费", "准备消费", "#f59e0b"),
        Status("在消费中", "在消费中", "#3b82f6"),
        Status("已消费", "已消费", "#16a34a"),
    ),
    terminal="已消费", color_field="type",
    fields=(
        Field("type", "形式", "enum", TYPES, filterable=True, pill=True),
        Field("topic", "领域", "enum", TOPICS, filterable=True, pill=True, none_label="未分"),
        Field("priority", "优先级", "enum", PRIORITIES, filterable=True, pill=True),
        Field("url", "内容地址", "url"),
        Field("link", "本地笔记", "path"),
        Field("body", "备注", "text"),
    ),
)

OUTPUT = Board(
    key="output", name="内容输出", prefix="输出", id_kind="number",
    # The empty status comes first, as on the task board, so a card that has none waits on the left to be sorted into a column.
    statuses=(
        Status(None, "无状态", "#d4d4d8", side=True),
        Status("想法", "想法", "#a1a1aa"),
        Status("写作中", "写作中", "#3b82f6"),
        Status("待发布", "待发布", "#f59e0b"),
        Status("已发布", "已发布", "#16a34a"),
    ),
    terminal="已发布", color_field=None,
    fields=(
        Field("difficulty", "难度", "enum", DIFFICULTIES, filterable=True, pill=True),
        Field("priority", "优先级", "enum", PRIORITIES, filterable=True, pill=True),
        Field("link", "草稿路径", "path"),
        Field("body", "备注", "text"),
    ),
)

STUDY = Board(
    key="study", name="学习", prefix=None, id_kind="section",
    statuses=(
        Status("未开始", "未开始", "#a1a1aa"),
        Status("准备学习", "准备学习", "#f59e0b"),
        Status("学习中", "学习中", "#3b82f6"),
        Status("已完成", "已完成", "#16a34a"),
        Status("已跳过", "已跳过", "#d4d4d8", side=True),
    ),
    terminal="已完成", color_field="course",
    fields=(
        Field("value", "对项目价值", "enum", VALUES, filterable=True, pill=True, none_label="未评估"),
        Field("lectures", "讲数", "number"),
        Field("minutes", "时长", "number"),
        Field("optional", "可选章节", "flag"),
        Field("target", "项目落点", "text"),
        Field("code", "代码目录", "text", editable=False),
        Field("body", "笔记", "text"),
    ),
)

TASK = Board(
    key="task", name="任务", prefix=None, id_kind="issue",
    statuses=(Status(None, "无 Status", "#d4d4d8"),),
    terminal=None, color_field="repo", external=True, can_add=False, can_delete=False,
    fields=(
        Field("repo", "仓库", "enum", REPOS, filterable=True, editable=False),
        Field("difficulty", "难度", "enum", DIFFICULTIES, filterable=True, pill=True),
        Field("priority", "优先级", "enum", PRIORITIES, pill=True),
        Field("url", "issue 地址", "url", editable=False),
        Field("body", "正文", "text", editable=False),
    ),
)


# --- Run time definitions -----------------------------------------------------


def course_option(course_id: str, label: str, index: int) -> Option:
    """The enum option that stands for one course in the study board."""
    color, tint, ink = COURSE_COLORS.get(course_id) or FALLBACK_COLORS[index % len(FALLBACK_COLORS)]
    return Option(course_id, color, tint, ink, label or course_id)


def resolve_study(courses: list[dict]) -> Board:
    """The study board with one course option per course of the table, in table order."""
    options = tuple(
        course_option(course["id"], course["data"].get("label") or "", index) for index, course in enumerate(courses)
    )
    return replace(STUDY, fields=(Field("course", "课程", "enum", options, required=True, filterable=True, editable=False), *STUDY.fields))


def resolve_task(status_names: list[str] | None, extra_options: dict[str, list[str]] | None = None) -> Board:
    """The task board with the Status options of the mirror, or the known ones before the first sync.

    extra_options lists the option names of the difficulty and priority fields
    as GitHub defines them. A name the board does not know yet is appended as
    a gray chip, so a value added on GitHub still shows up.
    """
    names = TASK_DEFAULT_STATUSES if status_names is None else status_names
    statuses = (Status(None, "无 Status", "#d4d4d8"),) + tuple(
        Status(name, name, TASK_STATUS_COLORS.get(name) or FALLBACK_COLORS[index % len(FALLBACK_COLORS)][0])
        for index, name in enumerate(names)
    )
    extra_options = extra_options or {}

    def with_extras(field: Field) -> Field:
        known = {option.value for option in field.options}
        added = tuple(_chip(name) for name in extra_options.get(field.key, ()) if name not in known)
        return replace(field, options=field.options + added) if added else field

    return replace(
        TASK, statuses=statuses,
        fields=tuple(with_extras(field) if field.key in ("difficulty", "priority") else field for field in TASK.fields),
    )


def task_status_names(meta: dict | None) -> list[str] | None:
    """The Status option names stored by the last sync, in the order GitHub lists them."""
    if not meta:
        return None
    fields = meta.get("fields") or {}
    status = fields.get("Status") or {}
    order = status.get("order")
    return list(order) if order else None


def task_extra_options(meta: dict | None) -> dict[str, list[str]]:
    """The option names of the difficulty and priority fields stored by the last sync."""
    if not meta:
        return {}
    fields = meta.get("fields") or {}
    return {
        key: list((fields.get(name) or {}).get("order") or [])
        for key, name in (("difficulty", "难度"), ("priority", "Priority"))
    }
