"""Reading and writing the GitHub Project without touching the network."""

import io
import json
import urllib.error

import pytest

from boards import github
from boards.github import GitHubClient, GitHubError, _items

PAGE = {
    "user": {"projectV2": {
        "id": "PVT_1",
        "fields": {"nodes": [
            {"id": "f1", "name": "Status", "options": [{"id": "s1", "name": "Backlog"}, {"id": "s2", "name": "Done"}]},
            {"id": "f2", "name": "Title", "options": None},
            None,
        ]},
        "items": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
            {
                "id": "PVTI_1",
                "content": {"number": 7, "title": "Seven", "body": "Body", "state": "OPEN", "url": "https://g/7",
                            "createdAt": "2026-11-01T08:00:00Z", "repository": {"name": "persona-agent"},
                            "labels": {"nodes": [{"name": "bug"}, None]}},
                "fieldValues": {"nodes": [
                    {"name": "Backlog", "field": {"name": "Status"}},
                    {"name": "High", "field": {"name": "难度"}},
                    {"name": None, "field": {"name": "Priority"}},
                    {"field": {"name": "Status"}},
                ]},
            },
            {"id": "PVTI_draft", "content": None},
            {"id": "PVTI_empty"},
        ]},
    }},
}


class PagedClient(GitHubClient):
    """A client whose two pages are canned, which records the cursor it was asked for."""

    def __init__(self):
        super().__init__("ghp_x")
        self.cursors = []

    def _post(self, payload):
        self.cursors.append(payload["variables"]["cursor"])
        return PAGE


def test_items_skip_what_is_not_an_issue_and_collect_the_values():
    items = _items(PAGE["user"]["projectV2"]["items"]["nodes"])
    assert items == [{
        "itemId": "PVTI_1", "number": 7, "title": "Seven", "body": "Body", "state": "OPEN", "url": "https://g/7",
        "createdAt": "2026-11-01T08:00:00Z", "repoName": "persona-agent", "labels": ["bug"],
        "values": {"Status": "Backlog", "难度": "High"},
    }]


def test_fetch_reads_the_fields_and_follows_the_pages():
    client = PagedClient()
    data = client.fetch()
    assert data["projectId"] == "PVT_1"
    assert data["fields"] == {
        "Status": {"id": "f1", "options": {"Backlog": "s1", "Done": "s2"}, "order": ["Backlog", "Done"]},
        # A field without options is kept as an empty one, which is harmless to the mirror.
        "Title": {"id": "f2", "options": {}, "order": []},
    }
    assert len(data["items"]) == 1 and client.cursors == [None]


def test_fetch_stops_when_the_project_is_missing():
    class Empty(GitHubClient):
        def _post(self, payload):
            return {"user": None}

    with pytest.raises(GitHubError, match="找不到这个 Project"):
        Empty("ghp_x").fetch()


def _answer_with(monkeypatch, body=None, error=None):
    """Replace the network with one canned answer and return what was sent."""
    sent = {}

    def urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["headers"] = dict(request.headers)
        sent["body"] = json.loads(request.data.decode("utf-8"))
        if error is not None:
            raise error
        return io.BytesIO(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(github.urllib.request, "urlopen", urlopen)
    return sent


def test_the_token_travels_as_a_bearer_header(monkeypatch):
    sent = _answer_with(monkeypatch, body={"data": {"viewer": {"login": "Code-MonkeyZhang"}}})
    assert GitHubClient(" ghp_x ").whoami() == "Code-MonkeyZhang"
    assert sent["url"] == github.API and sent["headers"]["Authorization"] == "Bearer ghp_x"
    assert sent["body"] == {"query": github.VIEWER_QUERY}


@pytest.mark.parametrize("code, message", [
    (401, "Token 无效或已过期，请重新录入"),
    (403, "GitHub 拒绝了请求，请检查 Token 的权限或是否超出了速率限制"),
    (404, "找不到这个 Project，请检查登录名与编号"),
    (500, "GitHub 返回了 HTTP 500"),
])
def test_http_errors_say_what_to_do(monkeypatch, code, message):
    _answer_with(monkeypatch, error=urllib.error.HTTPError(github.API, code, "boom", {}, None))
    with pytest.raises(GitHubError, match=message):
        GitHubClient("ghp_x").whoami()


def test_a_connection_problem_is_named(monkeypatch):
    _answer_with(monkeypatch, error=urllib.error.URLError("no route"))
    with pytest.raises(GitHubError, match="连不上 GitHub"):
        GitHubClient("ghp_x").whoami()


def test_a_graphql_error_is_reported_with_its_message(monkeypatch):
    _answer_with(monkeypatch, body={"errors": [{"message": "Field 'x' is missing"}]})
    with pytest.raises(GitHubError, match="GitHub 返回：Field 'x' is missing"):
        GitHubClient("ghp_x").whoami()


def test_an_answer_without_data_is_an_error(monkeypatch):
    _answer_with(monkeypatch, body={"data": None})
    with pytest.raises(GitHubError, match="空数据"):
        GitHubClient("ghp_x").whoami()


def test_the_mutations_send_the_option_ids(monkeypatch):
    sent = []
    monkeypatch.setattr(GitHubClient, "_post", lambda self, payload: sent.append(payload) or {"projectV2Item": {"id": "x"}})
    client = GitHubClient("ghp_x")
    client.set_option("PVT_1", "PVTI_1", "f1", "s2")
    client.clear_option("PVT_1", "PVTI_1", "f1")
    assert [payload["query"] for payload in sent] == [github.SET_OPTION, github.CLEAR_OPTION]
    assert sent[0]["variables"] == {"input": {
        "projectId": "PVT_1", "itemId": "PVTI_1", "fieldId": "f1", "value": {"singleSelectOptionId": "s2"},
    }}
    assert sent[1]["variables"] == {"input": {"projectId": "PVT_1", "itemId": "PVTI_1", "fieldId": "f1"}}


def test_fetch_passes_the_cursor_from_one_page_to_the_next():
    class TwoPages(GitHubClient):
        def __init__(self):
            super().__init__("ghp_x")
            self.cursors = []

        def _post(self, payload):
            cursor = payload["variables"]["cursor"]
            self.cursors.append(cursor)
            page = {"id": "PVT_1", "fields": {"nodes": []}, "items": {"pageInfo": {}, "nodes": [
                {"id": f"PVTI_{cursor}", "content": {"number": 1, "repository": {"name": "r"}}},
            ]}}
            page["items"]["pageInfo"] = {"hasNextPage": cursor is None, "endCursor": "c1"}
            return {"user": {"projectV2": page}}

    client = TwoPages()
    assert [item["itemId"] for item in client.fetch()["items"]] == ["PVTI_None", "PVTI_c1"]
    assert client.cursors == [None, "c1"]
