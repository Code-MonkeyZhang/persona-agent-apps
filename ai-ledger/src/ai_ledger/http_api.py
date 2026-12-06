"""HTTP and WebSocket channel for the ledger panel.

The panel fetches its data over JSON endpoints, sends its own edits over the
same endpoints, and keeps one WebSocket open for change signals. A change made
by an Agent tool call arrives as a signal naming the entry it touched, which
the panel brings into view.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import backup, money
from .demo import DemoLedger
from .agent import LedgerService, local_now
from .db import LedgerDB, LedgerError, from_iso, make_draft, to_iso

KINDS = ("expense", "income")


class ApiError(Exception):
    """A request the panel sent could not be served."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def api(handler):
    """Turn handler exceptions into JSON errors the panel can show."""

    async def wrapped(request: Request):
        try:
            return await handler(request)
        except ApiError as e:
            return JSONResponse({"error": e.message}, status_code=e.status)
        except LedgerError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        except KeyError as e:
            return JSONResponse({"error": f"缺少参数 {e.args[0]}"}, status_code=400)
        except (TypeError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    return wrapped


class PanelHub:
    """The set of connected panel sockets and the broadcast over them.

    A message about the real ledger is dropped while the panel shows demo
    data, so the two never mix on screen.
    """

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        # Says whether the panel is on demo data. The HTTP app replaces it once the demo ledger exists.
        self.demo_active: Callable[[], bool] = lambda: False

    async def accept(self, websocket: WebSocket, version: str) -> None:
        await websocket.accept()
        self._clients.add(websocket)
        await websocket.send_json({"type": "init", "version": version})

    async def release(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self, message: dict, *, real_only: bool = False) -> None:
        """Send to every socket. A message about the real ledger is skipped while demo data is shown."""
        if real_only and self.demo_active():
            return
        dead: set[WebSocket] = set()
        for client in self._clients:
            try:
                await client.send_json(message)
            except Exception:
                dead.add(client)
        self._clients -= dead

    async def listen(self, websocket: WebSocket) -> None:
        """Keep the socket open and drop it when the panel goes away."""
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            await self.release(websocket)


class SPAStaticFiles(StaticFiles):
    """Static files that send client-side routes back through the shell entry.

    The UI build uses relative asset paths, which only resolve at the shallow
    entry URLs, so a deep link cannot be answered with the shell page directly.
    Instead we 302 to the entry with the original path in ?r= and the client
    restores the route. Asset-looking paths stay a plain 404.
    """

    _STATIC_SUFFIXES = {
        ".js", ".css", ".map", ".png", ".jpg", ".svg", ".ico",
        ".woff", ".woff2", ".html", ".json",
    }

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            root, ext = os.path.splitext(path)
            if not root or ext in self._STATIC_SUFFIXES:
                raise
            return RedirectResponse(self._deep_link_location(path))

    def _deep_link_location(self, path: str) -> str:
        parts = [p for p in path.split("/") if p]
        if parts and parts[0] == "mobile":
            target = "/" + "/".join(parts[1:])
            location = "../" * (len(parts) - 1) + "mobile"
        else:
            target = "/" + path
            location = "../" * (len(parts) - 1) if len(parts) > 1 else "./"
        return f"{location}?r={quote(target, safe='/')}"


async def _body(request: Request) -> dict:
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise ApiError(400, "请求内容不是有效的 JSON")
    if not isinstance(data, dict):
        raise ApiError(400, "请求内容不是 JSON 对象")
    return data


def _text(data: dict, key: str) -> str | None:
    """Trimmed text of a field, None when absent or blank."""
    if data.get(key) is None:
        return None
    value = str(data[key]).strip()
    return value or None


def _kind(value: object, default: str) -> str:
    kind = default if value in (None, "") else str(value)
    if kind not in KINDS:
        raise ApiError(400, "收支类型无法识别")
    return kind


def _aliases(value: object) -> list[str]:
    """Aliases arrive either as a list or as a dun-hao separated string."""
    if isinstance(value, list):
        parts = [str(item) for item in value]
    else:
        parts = str(value or "").replace(",", "、").split("、")
    return [part.strip() for part in parts if part.strip()]


def _moment(value: object) -> datetime:
    parsed = from_iso(str(value)) if value not in (None, "") else None
    if parsed is None:
        raise ApiError(400, "账目时间无法识别")
    return parsed


def _download_headers(stem: str, extension: str) -> dict:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{stem}-{stamp}{extension}')}"}


def create_http_app(real_service: LedgerService, hub: PanelHub, ui_dir: Path,
                    icon_path: Path, version: str, schema_version: int) -> Starlette:
    """Build the Starlette app that serves the panel and its API.

    Every route reads and writes the ledger the panel is showing, which is the
    real one until demo data is loaded. Agent tool calls always write the real
    ledger, whatever the panel shows.
    """
    demo = DemoLedger(real_service.db.path)
    hub.demo_active = lambda: demo.active

    def shown() -> LedgerDB:
        """The ledger the panel is showing right now."""
        return demo.db if demo.active else real_service.db

    async def notify(reason: str) -> None:
        """Tell the panel that the ledger it shows has changed."""
        await hub.broadcast({"type": "change", "reason": reason})

    # --- Reads ----------------------------------------------------------------

    @api
    async def bootstrap(_request: Request):
        return JSONResponse({
            "version": version,
            "schemaVersion": schema_version,
            "demo": demo.active,
            "now": to_iso(local_now()),
            "categories": shown().categories(),
        })

    @api
    async def list_transactions(request: Request):
        params = request.query_params
        start, end = from_iso(params.get("from")), from_iso(params.get("to"))
        if start is None or end is None:
            raise ApiError(400, "缺少 from 或 to 参数")
        return JSONResponse({
            "transactions": shown().transactions(to_iso(start), to_iso(end)),
            "summary": shown().summary(to_iso(start), to_iso(end)),
        })

    @api
    async def storage(_request: Request):
        return JSONResponse({"localDataBytes": shown().storage_bytes()})

    # --- Transaction edits from the panel ------------------------------------

    @api
    async def create_transaction(request: Request):
        data = await _body(request)
        category = shown().category(str(data.get("categoryId") or ""))
        if category is None or not category["isEnabled"]:
            raise LedgerError("所选分类已停用，请重新选择")
        kind = _kind(data.get("kind"), "expense")
        if category["kind"] != kind:
            raise LedgerError("分类与收支类型不匹配")
        title = _text(data, "title")
        if title is None:
            raise ApiError(400, "请输入标题")
        draft = make_draft(
            kind=kind,
            amount_minor=money.minor_units(data.get("amount")),
            occurred_at=to_iso(_moment(data.get("occurredAt")) if data.get("occurredAt") else local_now()),
            category_id=category["id"],
            title=title,
            merchant=_text(data, "merchant"),
            note=_text(data, "note"),
            source="manual",
        )
        item = shown().insert([draft])[0]
        await notify("transactions")
        return JSONResponse(item, status_code=201)

    @api
    async def patch_transaction(request: Request):
        data = await _body(request)
        current = shown().transaction(request.path_params["transaction_id"])
        if current is None:
            raise LedgerError("没有找到要修改的账目")
        kind = _kind(data.get("kind"), current["kind"])
        title = current["title"] if data.get("title") is None else (_text(data, "title") or "")
        if not title:
            raise ApiError(400, "请输入标题")
        occurred = current["occurredAt"] if data.get("occurredAt") in (None, "") else to_iso(_moment(data.get("occurredAt")))
        item = shown().update(current["id"], make_draft(
            id=current["id"],
            kind=kind,
            amount_minor=current["amountMinor"] if data.get("amount") in (None, "") else money.minor_units(data["amount"]),
            occurred_at=occurred,
            category_id=str(data.get("categoryId") or current["categoryID"]),
            title=title,
            merchant=current["merchant"] if "merchant" not in data else _text(data, "merchant"),
            note=current["note"] if "note" not in data else _text(data, "note"),
            source=current["source"],
            client_request_id=current["clientRequestID"],
            currency_code=current["currencyCode"],
        ))
        await notify("transactions")
        return JSONResponse(item)

    @api
    async def remove_transaction(request: Request):
        shown().delete(request.path_params["transaction_id"])
        await notify("transactions")
        return JSONResponse({"ok": True})

    # --- Categories ----------------------------------------------------------

    @api
    async def create_category(request: Request):
        data = await _body(request)
        name = _text(data, "name")
        if name is None:
            raise ApiError(400, "请输入分类名称")
        kind = _kind(data.get("kind"), "expense")
        category = shown().save_category(
            str(uuid.uuid4()), kind, name,
            _text(data, "symbolName") or ("tag.fill" if kind == "expense" else "banknote.fill"),
            _text(data, "colorHex") or "F4A51C",
            _aliases(data.get("aliases")),
            sort_order=1000 + int.from_bytes(os.urandom(2), "big") % 1000,
        )
        await notify("categories")
        return JSONResponse(category, status_code=201)

    @api
    async def patch_category(request: Request):
        data = await _body(request)
        current = shown().category(request.path_params["category_id"])
        if current is None:
            raise ApiError(404, "没有找到这个分类")
        if set(data) == {"isEnabled"}:
            category = shown().set_category_enabled(current["id"], bool(data["isEnabled"]))
        else:
            category = shown().save_category(
                current["id"], current["kind"], _text(data, "name") or current["name"],
                _text(data, "symbolName") or current["symbolName"],
                _text(data, "colorHex") or current["colorHex"],
                _aliases(data["aliases"]) if "aliases" in data else current["aliases"],
                is_enabled=bool(data["isEnabled"]) if "isEnabled" in data else current["isEnabled"],
                is_default=current["isDefault"],
            )
        await notify("categories")
        return JSONResponse(category)

    # --- Data section of the settings page ----------------------------------

    @api
    async def export_json(_request: Request):
        return JSONResponse(backup.export_json(shown()), headers=_download_headers("账舟-备份", ".json"))

    @api
    async def export_csv(_request: Request):
        return Response(
            backup.export_csv(shown()), media_type="text/csv; charset=utf-8",
            headers=_download_headers("账舟-明细", ".csv"),
        )

    @api
    async def import_json(request: Request):
        data = await _body(request)
        package = data
        if "content" in data:
            try:
                package = json.loads(str(data["content"]))
            except ValueError:
                raise ApiError(400, "粘贴的内容不是有效的 JSON")
        added = backup.import_json(shown(), package)
        await notify("transactions")
        return JSONResponse({"imported": added})

    @api
    async def enter_demo(_request: Request):
        """Switch the panel to a fresh demo ledger filled with sample entries."""
        loaded = demo.enter()
        await notify("dataset")
        return JSONResponse({"loaded": loaded, "demo": True})

    @api
    async def exit_demo(_request: Request):
        """Switch the panel back to the real ledger and delete the demo ledger."""
        demo.discard()
        await notify("dataset")
        return JSONResponse({"demo": False})

    @api
    async def clear_transactions(_request: Request):
        cleared = shown().clear_transactions()
        await notify("transactions")
        return JSONResponse({"cleared": cleared})

    # --- Socket and static wiring -------------------------------------------

    async def socket(websocket: WebSocket):
        await hub.accept(websocket, version)
        await hub.listen(websocket)

    async def icon(_request: Request):
        return FileResponse(icon_path)

    async def mobile_page(_request: Request):
        return FileResponse(ui_dir / "mobile.html")

    return Starlette(routes=[
        Route("/icon.png", icon),
        Route("/mobile", mobile_page),
        WebSocketRoute("/ws", socket),
        WebSocketRoute("/mobile/ws", socket),
        Route("/api/bootstrap", bootstrap),
        Route("/api/transactions", create_transaction, methods=["POST"]),
        Route("/api/transactions", list_transactions),
        Route("/api/transactions/{transaction_id}", patch_transaction, methods=["PATCH"]),
        Route("/api/transactions/{transaction_id}", remove_transaction, methods=["DELETE"]),
        Route("/api/categories", create_category, methods=["POST"]),
        Route("/api/categories/{category_id}", patch_category, methods=["PATCH"]),
        Route("/api/export/json", export_json),
        Route("/api/export/csv", export_csv),
        Route("/api/import/json", import_json, methods=["POST"]),
        Route("/api/demo", enter_demo, methods=["POST"]),
        Route("/api/demo", exit_demo, methods=["DELETE"]),
        Route("/api/clear-transactions", clear_transactions, methods=["POST"]),
        Route("/api/storage", storage),
        # Static UI build. Must be last so it never shadows the routes above.
        Mount("/", app=SPAStaticFiles(directory=str(ui_dir), html=True), name="ui"),
    ])
