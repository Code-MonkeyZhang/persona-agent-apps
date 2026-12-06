"""MCP tool definitions and dispatch for the AI ledger."""

from __future__ import annotations

import mcp.types as types

from .agent import INJECTED_PARAMS, LedgerService, ToolResult
from .prompts import load_prompt

# Both are optional in every schema: the platform always supplies them, the model never does.
_INJECTED_PARAMS = {
    name: {"type": "string", "description": "平台自动注入，无需填写"} for name in INJECTED_PARAMS
}

_ENTRY_FIELDS = {
    "kind": {"type": "string", "enum": ["expense", "income"], "description": "收支类型，可选，默认 expense"},
    "amount": {"type": "number", "description": "金额，单位元，正数。用户没说金额时留空，不要猜"},
    "category": {
        "type": "string",
        "description": "分类名称或别名，只能从 list_categories 返回的启用分类里选。判断不了时留空",
    },
    "title": {"type": "string", "description": "标题，简洁保留商户或对象，可选，默认用分类名"},
    "merchant": {"type": "string", "description": "商户，可选"},
    "note": {"type": "string", "description": "备注，数量等补充信息放这里，可选"},
    "date": {
        "type": "string",
        "description": "账目时间，YYYY-MM-DD 或 YYYY-MM-DD HH:MM，可选，默认当前时间。用户没提日期就不要传",
    },
}

TOOLS = [
    types.Tool(
        name="record_transaction",
        description=load_prompt("record_transaction"),
        inputSchema={
            "type": "object",
            "properties": {
                **_ENTRY_FIELDS,
                "allow_duplicate": {
                    "type": "boolean",
                    "description": "用户明确表示要再记一笔与刚才相同的账时传 true，可选",
                },
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="update_transaction",
        description=load_prompt("update_transaction"),
        inputSchema={
            "type": "object",
            "required": ["transaction_id"],
            "properties": {
                "transaction_id": {
                    "type": "string",
                    "description": "要修改的账目编号，来自 query_transactions 返回里每条前面的 [编号]",
                },
                **_ENTRY_FIELDS,
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="delete_transaction",
        description=load_prompt("delete_transaction"),
        inputSchema={
            "type": "object",
            "required": ["transaction_id"],
            "properties": {
                "transaction_id": {
                    "type": "string",
                    "description": "要删除的账目编号，来自 query_transactions 返回里每条前面的 [编号]",
                },
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="query_transactions",
        description=load_prompt("query_transactions"),
        inputSchema={
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["expense", "income"], "description": "只看支出或收入，可选"},
                "category": {"type": "string", "description": "按分类名称或别名过滤，可选"},
                "keyword": {"type": "string", "description": "搜索标题、商户和备注，可选"},
                "date": {"type": "string", "description": "只看某一天，YYYY-MM-DD，可选"},
                "start_date": {"type": "string", "description": "起始日期，YYYY-MM-DD，包含当天，可选"},
                "end_date": {"type": "string", "description": "结束日期，YYYY-MM-DD，包含当天，可选"},
                "limit": {"type": "integer", "description": "最多返回条数，可选。不传时间时默认 10，否则最多 500"},
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="get_summary",
        description=load_prompt("get_summary"),
        inputSchema={
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["week", "month", "year"], "description": "周期，可选，默认 month"},
                "date": {"type": "string", "description": "锚点日期 YYYY-MM-DD，取这一天所在的周期，可选，默认今天"},
                **_INJECTED_PARAMS,
            },
        },
    ),
    types.Tool(
        name="list_categories",
        description=load_prompt("list_categories"),
        inputSchema={
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["expense", "income"], "description": "只看支出或收入分类，可选"},
                **_INJECTED_PARAMS,
            },
        },
    ),
]

MUTATING_TOOLS = {"record_transaction", "update_transaction", "delete_transaction"}


def dispatch(service: LedgerService, name: str, arguments: dict | None) -> ToolResult:
    """Run one tool by name. Read tools change nothing, so they carry no change."""
    args = arguments or {}
    if name == "record_transaction":
        return service.record(args)
    if name == "update_transaction":
        return service.update(args)
    if name == "delete_transaction":
        return service.delete(args)
    if name == "query_transactions":
        return ToolResult(service.query(args))
    if name == "get_summary":
        return ToolResult(service.summary(args))
    if name == "list_categories":
        return ToolResult(service.list_categories(args))
    raise KeyError(name)
