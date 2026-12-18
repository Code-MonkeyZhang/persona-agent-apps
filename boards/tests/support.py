"""Canned data and clients that answer without the network."""

import copy

from boards.github import GitHubError
from boards.webtitle import TitleError

# The link the helper that adds a card uses, and the title its page names.
VIDEO = "https://www.youtube.com/watch?v=1"
VIDEO_TITLE = "黄仁勋专访：算力的未来"


def issue(number, repo="persona-agent", *, state="OPEN", **values):
    """One issue of the canned Project. values names the single select fields it carries."""
    return {
        "itemId": f"PVTI_{repo}_{number}", "number": number, "title": f"Issue {number}", "body": f"Body of {number}",
        "state": state, "url": f"https://github.com/Code-MonkeyZhang/{repo}/issues/{number}",
        "createdAt": f"2026-11-{number % 28 + 1:02d}T08:00:00Z", "repoName": repo,
        "labels": ["enhancement"] if number % 2 else [], "values": values,
    }


def canned_project():
    """A Project with the three fields, four open issues and a closed one.

    Issue 154 exists in both repositories, which is the case a bare number
    cannot settle.
    """
    return {
        "projectId": "PVT_project",
        "fields": {
            "Status": {"id": "f_status", "options": {"Backlog": "s1", "Ready": "s2", "In progress": "s3", "In review": "s4", "Done": "s5"},
                       "order": ["Backlog", "Ready", "In progress", "In review", "Done"]},
            "难度": {"id": "f_difficulty", "options": {"Hard": "d1", "Med": "d2", "Easy": "d3"}, "order": ["Hard", "Med", "Easy"]},
            "Priority": {"id": "f_priority", "options": {"P0": "p0", "P1": "p1", "P2": "p2", "P3": "p3"},
                         "order": ["P0", "P1", "P2", "P3"]},
        },
        "items": [
            issue(154, Status="In progress", **{"难度": "Med", "Priority": "P1"}),
            issue(154, "persona-agent-mobile", Status=None, **{"难度": "Easy", "Priority": "P1"}),
            issue(32, Status="Ready", **{"难度": "Easy", "Priority": None}),
            issue(7, Status="Retired option", **{"难度": None, "Priority": "P0"}),
            issue(99, state="CLOSED", Status="Done", **{"难度": "Hard", "Priority": "P3"}),
        ],
    }


class FakeGitHub:
    """Answers like the GitHub client from a canned Project and records every write."""

    def __init__(self, project):
        self.project = project
        # When set, every call fails with this message.
        self.failure = None
        self.writes: list[tuple] = []
        self.fetches = 0

    def _gate(self) -> None:
        if self.failure:
            raise GitHubError(self.failure)

    def whoami(self) -> str:
        self._gate()
        return "Code-MonkeyZhang"

    def fetch(self) -> dict:
        self._gate()
        self.fetches += 1
        return copy.deepcopy(self.project)

    def set_option(self, project_id, item_id, field_id, option_id) -> None:
        self._gate()
        self.writes.append(("set", item_id, field_id, option_id))

    def clear_option(self, project_id, item_id, field_id) -> None:
        self._gate()
        self.writes.append(("clear", item_id, field_id))


class FakeTitles:
    """Answers like the title reader from a dict of link to title, and records every link it was asked about."""
    def __init__(self, answers: dict[str, str] | None = None) -> None:
        self.answers = answers or {}
        # When set, every call fails with this message.
        self.failure: str | None = None
        self.calls: list[str] = []

    def __call__(self, url: str) -> str:
        self.calls.append(url)
        if self.failure:
            raise TitleError(self.failure)
        if url not in self.answers:
            raise TitleError("页面没有标题")
        return self.answers[url]


def legacy_package():
    """The three old data.json files, small enough to read, with a few odd values in them."""
    return {
        "input": {"savedAt": "2026-12-10T15:12:20.517Z", "version": 3, "nextId": 4, "items": [
            {"id": "1", "title": "年终总结", "body": "", "type": "文章", "topic": "人文", "priority": "P2", "status": "存货",
             "url": "https://zhuanlan.zhihu.com/p/1", "link": None, "createdAt": "2026-01-05T02:47:24.424Z", "consumedAt": None},
            {"id": "2", "title": "黄仁勋专访", "body": "看过一半", "type": "播客", "topic": "行业", "priority": "P0", "status": "已消费",
             "url": "https://www.youtube.com/watch?v=2", "link": "收集/专访.md", "createdAt": "2026-02-05T02:47:24.424Z",
             "consumedAt": "2026-03-05T02:47:24.424Z"},
            {"id": "3", "title": "旧形式", "body": "", "type": "杂志", "topic": "火星", "priority": "P9", "status": "不存在",
             "url": None, "link": None, "createdAt": None, "consumedAt": None},
        ]},
        "output": {"nextId": 3, "items": [
            {"id": "1", "title": "想法一", "body": "b", "difficulty": "Easy", "priority": "P0", "status": "想法",
             "link": "市场/一.md", "createdAt": "2026-11-16T00:00:00.000Z"},
            {"id": "2", "title": "没状态", "body": "", "difficulty": None, "priority": None, "status": None,
             "link": None, "createdAt": "2026-11-16T00:00:00.000Z"},
        ]},
        "study": {"version": 5, "courses": [
            {"id": "react", "label": "React", "title": "Ultimate React", "instructor": "Jonas", "platform": "Udemy",
             "url": "https://udemy.com/react", "material": "framework/React", "codeRoot": "ultimate-react-course", "sections": [
                 {"id": 1, "title": "Welcome", "optional": False, "lectures": 5, "minutes": 31, "status": "已完成",
                  "value": "低", "target": None, "note": "", "code": "01-intro", "doneAt": None},
                 {"id": 12, "title": "Effects", "optional": False, "lectures": 19, "minutes": 193, "status": "未开始",
                  "value": "高", "target": "App.tsx", "note": "重点", "code": "07-usepopcorn", "doneAt": None},
             ]},
            {"id": "javascript", "label": "JavaScript", "title": "Complete JavaScript", "instructor": "Jonas",
             "platform": "Udemy", "url": "https://udemy.com/js", "material": "language/JS", "codeRoot": "project",
             "sections": [
                 {"id": 3, "title": "JS three", "optional": True, "lectures": 4, "minutes": 22, "status": "学习中",
                  "value": None, "target": None, "note": "", "code": None, "doneAt": None},
             ]},
        ]},
    }
