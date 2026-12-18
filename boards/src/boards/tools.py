"""MCP tool definitions and dispatch for the boards."""

from __future__ import annotations

import mcp.types as types

from .prompts import load_prompt
from .service import INJECTED_PARAMS, BoardService, ToolResult

# Both are optional in every schema: the platform always supplies them, the model never does.
_INJECTED_PARAMS = {
    name: {"type": "string", "description": "平台自动注入，无需填写"} for name in INJECTED_PARAMS
}

_BOARD = {
    "type": "string",
    "enum": ["task", "study", "input", "output"],
    "description": "看板：task 任务、study 学习、input 内容输入、output 内容输出",
}

_FIELDS = {
    "type": {"type": "string", "description": "形式，仅 input：视频、播客、文章、博客、论文。判断不了就留空，不要猜"},
    "topic": {"type": "string", "description": "领域，仅 input：技术、行业、商业、人文、娱乐。判断不了就留空，不要猜"},
    "priority": {"type": "string", "description": "优先级，input、output、task 用：P0、P1、P2、P3。传 未定 表示还没定"},
    "difficulty": {"type": "string", "description": "难度，output、task 用：Hard、Med、Easy。传 未定 表示还没定"},
    "value": {"type": "string", "description": "对项目价值，仅 study：最高、高、中、低、无关"},
    "course": {"type": "string", "description": "课程 id，仅 study 新增章节时必填，如 react、react-native、javascript"},
    "url": {"type": "string", "description": "内容地址，仅 input，http 或 https 链接"},
    "link": {"type": "string", "description": "本地文件路径，input 是笔记或转文本，output 是草稿"},
    "body": {"type": "string", "description": "备注或笔记，可选"},
}

TOOLS = [
    types.Tool(
        name="board_list",
        description=load_prompt("board_list"),
        inputSchema={"type": "object", "properties": {**_INJECTED_PARAMS}},
    ),
    types.Tool(
        name="board_query",
        description=load_prompt("board_query"),
        inputSchema={
            "type": "object",
            "properties": {
                "board": {"type": "string", "enum": ["task", "study", "input", "output"], "description": "看板，可选。不传时四个看板都查"},
                "status": {"type": "string", "description": "只看某个状态，名称以 board_list 返回为准，可选"},
                "tag": {"type": "string", "description": "按卡片上的分类标签过滤，如 播客、技术、React、Easy 或 issue 的 label。传 未定 筛出还没分拣的卡片，可选"},
                "priority": {"type": "string", "description": "按优先级过滤，P0 到 P3，传 未定 筛出没定优先级的，可选"},
                "keyword": {"type": "string", "description": "搜索标题和备注，可选"},
                "limit": {"type": "integer", "description": "最多返回条数，可选，默认 20，最多 200"},
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="board_add",
        description=load_prompt("board_add"),
        inputSchema={
            "type": "object",
            "required": ["board"],
            "properties": {
                "board": _BOARD,
                "title": {
                    "type": "string",
                    "description": "标题。input 的卡片带了 url 时可以留空，服务会从链接读取标题，读不到时再向用户追问",
                },
                **_FIELDS,
                "allow_duplicate": {
                    "type": "boolean",
                    "description": "用户明确表示要再加一条与看板里已有内容相同的卡片时传 true，可选",
                },
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="board_move",
        description=load_prompt("board_move"),
        inputSchema={
            "type": "object",
            "required": ["board", "ids", "status"],
            "properties": {
                "board": _BOARD,
                "ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "要移动的编号数组，来自 board_query 返回里每条前面的 [编号]",
                },
                "status": {"type": "string", "description": "目标状态名，以 board_list 返回的为准"},
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="board_update",
        description=load_prompt("board_update"),
        inputSchema={
            "type": "object",
            "required": ["board", "id"],
            "properties": {
                "board": _BOARD,
                "id": {"type": "string", "description": "要修改的编号，来自 board_query 返回里每条前面的 [编号]"},
                "title": {"type": "string", "description": "新标题，可选"},
                **_FIELDS,
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="board_delete",
        description=load_prompt("board_delete"),
        inputSchema={
            "type": "object",
            "required": ["board", "id"],
            "properties": {
                "board": _BOARD,
                "id": {"type": "string", "description": "要删除的编号，来自 board_query 返回里每条前面的 [编号]"},
                **_INJECTED_PARAMS,
            },
        },
    ),
]

MUTATING_TOOLS = {"board_add", "board_move", "board_update", "board_delete"}


def dispatch(service: BoardService, name: str, arguments: dict | None) -> ToolResult:
    """Run one tool by name. Read tools change nothing, so they carry no change."""
    args = arguments or {}
    if name == "board_add":
        return service.tool_add(args)
    if name == "board_move":
        return service.tool_move(args)
    if name == "board_update":
        return service.tool_update(args)
    if name == "board_delete":
        return service.tool_delete(args)
    if name == "board_query":
        return ToolResult(service.tool_query(args))
    if name == "board_list":
        return ToolResult(service.tool_list(args))
    raise KeyError(name)


def touches_task(name: str, arguments: dict | None) -> bool:
    """Whether a call reads or writes the task mirror, which may need a sync first."""
    board = (arguments or {}).get("board")
    if name in ("board_list", "board_query"):
        return board in (None, "task", "任务")
    return board in ("task", "任务")
