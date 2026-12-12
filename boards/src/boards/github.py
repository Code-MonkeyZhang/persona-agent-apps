"""
Access to the GitHub Project the task board mirrors.

Only the GraphQL API is used. One query reads the single select fields of the
Project and every item of it, page by page. Two mutations set or clear the
value of one field on one item, which is all a move or a triage needs. Items
that are not issues, such as drafts, are skipped on the way in.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

# The Project the task board mirrors.
GH_LOGIN = "Code-MonkeyZhang"
PROJECT_NUMBER = 6
API = "https://api.github.com/graphql"

# The names of the three single select fields the board reads and writes.
STATUS_FIELD = "Status"
DIFFICULTY_FIELD = "难度"
PRIORITY_FIELD = "Priority"

PROJECT_QUERY = """query($login: String!, $number: Int!, $cursor: String) {
  user(login: $login) {
    projectV2(number: $number) {
      id
      fields(first: 20) {
        nodes { ... on ProjectV2SingleSelectField { id name options { id name } } }
      }
      items(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          content {
            ... on Issue {
              number title body state url createdAt
              repository { name }
              labels(first: 20) { nodes { name } }
            }
          }
          fieldValues(first: 20) {
            nodes {
              ... on ProjectV2ItemFieldSingleSelectValue {
                name
                field { ... on ProjectV2SingleSelectField { name } }
              }
            }
          }
        }
      }
    }
  }
}"""

SET_OPTION = (
    "mutation($input: UpdateProjectV2ItemFieldValueInput!) "
    "{ updateProjectV2ItemFieldValue(input: $input) { projectV2Item { id } } }"
)
CLEAR_OPTION = (
    "mutation($input: ClearProjectV2ItemFieldValueInput!) "
    "{ clearProjectV2ItemFieldValue(input: $input) { projectV2Item { id } } }"
)
VIEWER_QUERY = "query { viewer { login } }"


class GitHubError(Exception):
    """A request to GitHub failed, with a message that says why."""


def _http_message(error: urllib.error.HTTPError) -> str:
    if error.code == 401:
        return "Token 无效或已过期，请重新录入"
    if error.code == 403:
        return "GitHub 拒绝了请求，请检查 Token 的权限或是否超出了速率限制"
    if error.code == 404:
        return "找不到这个 Project，请检查登录名与编号"
    return f"GitHub 返回了 HTTP {error.code}"


class GitHubClient:
    """The small part of the GitHub API the task board needs."""

    def __init__(self, token: str, login: str = GH_LOGIN, project: int = PROJECT_NUMBER, timeout: float = 20) -> None:
        self._token = token.strip()
        self._login = login
        self._project = project
        self._timeout = timeout

    def _post(self, payload: dict) -> dict:
        """Send one GraphQL request and return its data, or raise with the reason."""
        request = urllib.request.Request(
            API,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            raise GitHubError(_http_message(error)) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise GitHubError(f"连不上 GitHub：{error}") from error
        if body.get("errors"):
            first = body["errors"][0]
            raise GitHubError(f"GitHub 返回：{first.get('message') if isinstance(first, dict) else first}")
        if not body.get("data"):
            raise GitHubError("GitHub 返回了空数据")
        return body["data"]

    def whoami(self) -> str:
        """The login the token belongs to. A failed call means the token is no good."""
        return self._post({"query": VIEWER_QUERY})["viewer"]["login"]

    def fetch(self) -> dict:
        """The Project's fields and every item on it.

        Returns the node id of the Project, the three fields with their
        option ids and order, and the items with the values they carry.
        """
        fields: dict[str, dict] = {}
        items: list[dict] = []
        cursor: str | None = None
        while True:
            data = self._post({"query": PROJECT_QUERY, "variables": {"login": self._login, "number": self._project, "cursor": cursor}})
            project = (data.get("user") or {}).get("projectV2")
            if not project:
                raise GitHubError("找不到这个 Project，请检查登录名与编号")
            for node in (project.get("fields") or {}).get("nodes") or []:
                if not node or not node.get("name"):
                    continue
                options = {option["name"]: option["id"] for option in node.get("options") or []}
                fields[node["name"]] = {"id": node["id"], "options": options, "order": list(options)}
            page = project.get("items") or {}
            items.extend(_items(page.get("nodes") or []))
            info = page.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                return {"projectId": project["id"], "fields": fields, "items": items}
            cursor = info["endCursor"]

    def set_option(self, project_id: str, item_id: str, field_id: str, option_id: str) -> None:
        """Give one single select field of one item a value."""
        self._post({"query": SET_OPTION, "variables": {"input": {
            "projectId": project_id, "itemId": item_id, "fieldId": field_id,
            "value": {"singleSelectOptionId": option_id},
        }}})

    def clear_option(self, project_id: str, item_id: str, field_id: str) -> None:
        """Empty one single select field of one item."""
        self._post({"query": CLEAR_OPTION, "variables": {"input": {
            "projectId": project_id, "itemId": item_id, "fieldId": field_id,
        }}})


def _items(nodes: list[dict]) -> list[dict]:
    """Turn one page of Project items into plain dicts, skipping what is not an issue."""
    items: list[dict] = []
    for node in nodes:
        content = node.get("content")
        if not content or "number" not in content:
            continue
        values: dict[str, str] = {}
        for value in (node.get("fieldValues") or {}).get("nodes") or []:
            field_name = (value.get("field") or {}).get("name")
            if field_name and value.get("name") is not None:
                values[field_name] = value["name"]
        labels = (content.get("labels") or {}).get("nodes") or []
        items.append({
            "itemId": node["id"],
            "number": content["number"],
            "title": content.get("title") or "",
            "body": content.get("body") or "",
            "state": content.get("state") or "OPEN",
            "url": content.get("url") or "",
            "createdAt": content.get("createdAt") or "",
            "repoName": (content.get("repository") or {}).get("name") or "",
            "labels": [label["name"] for label in labels if label and label.get("name")],
            "values": values,
        })
    return items
