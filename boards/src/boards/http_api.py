"""
HTTP and WebSocket channel for the boards panel.

The panel fetches its boards over JSON endpoints, sends its own edits over
the same endpoints, and keeps one WebSocket open for change signals. A
change made by an Agent tool call, by another panel or by a sync of the task
mirror arrives as a signal naming the board it touched, and the panel reads
that board again.

Anything that may wait on the network or on the store runs off the event
loop, so one slow GitHub sync never stalls the other panels.
"""

from __future__ import annotations

import json
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from .db import CardNotFound
from .github import GitHubError
from .service import BoardError, BoardService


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
        except BoardError as e:
            return JSONResponse({"error": e.message}, status_code=400)
        except CardNotFound as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        except GitHubError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        except KeyError as e:
            return JSONResponse({"error": f"缺少参数 {e.args[0]}"}, status_code=400)
        except (TypeError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    return wrapped


class PanelHub:
    """The set of connected panel sockets and the broadcast over them."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def accept(self, websocket: WebSocket, version: str) -> None:
        await websocket.accept()
        self._clients.add(websocket)
        await websocket.send_json({"type": "init", "version": version})

    async def release(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self, message: dict) -> None:
        """Send to every socket and forget the ones that have gone away."""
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


def create_http_app(service: BoardService, hub: PanelHub, ui_dir: Path, icon_path: Path, version: str) -> Starlette:
    """Build the Starlette app that serves the panel and its API."""

    async def call(function, *args, **kwargs):
        return await run_in_threadpool(function, *args, **kwargs)

    async def notify(reason: str, board: str, ids: list[str] | None = None) -> None:
        """Tell every panel that one board changed."""
        await hub.broadcast({"type": "change", "reason": reason, "board": board, "ids": ids or []})

    # --- Reads ----------------------------------------------------------------

    @api
    async def bootstrap(_request: Request):
        data = await call(service.bootstrap)
        return JSONResponse({**data, "version": version})

    @api
    async def list_cards(request: Request):
        board = await call(service.definition, request.path_params["board"])
        cards = await call(service.board_cards, board.key)
        return JSONResponse({"board": board.key, "cards": cards, "task": await call(service.task_state)})

    @api
    async def read_card(request: Request):
        return JSONResponse(await call(service.card, request.path_params["board"], request.path_params["card_id"]))

    @api
    async def read_note(request: Request):
        return JSONResponse(await call(service.read_note, request.path_params["board"], request.path_params["card_id"]))

    # --- Edits from the panel ---------------------------------------------------

    @api
    async def create_card(request: Request):
        data = await _body(request)
        board = await call(service.definition, request.path_params["board"])
        card = await call(service.create, board.key, data)
        await notify("panel", board.key, [card["id"]])
        return JSONResponse(card, status_code=201)

    @api
    async def patch_card(request: Request):
        data = await _body(request)
        board = await call(service.definition, request.path_params["board"])
        card = await call(service.patch, board.key, request.path_params["card_id"], data)
        await notify("panel", board.key, [card["id"]])
        return JSONResponse(card)

    @api
    async def delete_card(request: Request):
        board = await call(service.definition, request.path_params["board"])
        card = await call(service.remove, board.key, request.path_params["card_id"])
        await notify("panel", board.key, [card["id"]])
        return JSONResponse({"ok": True})

    @api
    async def move_cards(request: Request):
        data = await _body(request)
        board = await call(service.definition, request.path_params["board"])
        ids = data.get("ids")
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, list) or not ids:
            raise ApiError(400, "缺少要移动的卡片")
        moved, skipped, failed = await call(service.move, board.key, ids, data.get("status"))
        if moved:
            await notify("panel", board.key, [card["id"] for card in moved])
        return JSONResponse({"moved": moved, "skipped": skipped, "failed": failed})

    @api
    async def open_folder(request: Request):
        data = await _body(request)
        return JSONResponse(await call(service.open_folder, request.path_params["card_id"], data.get("kind")))

    @api
    async def fetch_card_title(request: Request):
        board = await call(service.definition, request.path_params["board"])
        card = await call(service.fetch_title, board.key, request.path_params["card_id"])
        await notify("panel", board.key, [card["id"]])
        return JSONResponse(card)

    # --- The task mirror and its token ------------------------------------------

    @api
    async def sync_tasks(request: Request):
        result = await call(service.sync_tasks, request.query_params.get("force") == "1")
        await notify("sync", "task")
        return JSONResponse(result)

    @api
    async def github_settings(_request: Request):
        state = await call(service.task_state)
        # The token itself never leaves the server.
        return JSONResponse({"configured": state["configured"], "owner": state["owner"], "project": state["project"]})

    @api
    async def save_github_token(request: Request):
        data = await _body(request)
        return JSONResponse(await call(service.save_token, data.get("token")))

    @api
    async def clear_github_token(_request: Request):
        await call(service.clear_token)
        return JSONResponse({"ok": True})

    # --- Socket and static wiring ----------------------------------------------

    async def socket(websocket: WebSocket):
        await hub.accept(websocket, version)
        await hub.listen(websocket)

    async def icon(_request: Request):
        return FileResponse(icon_path)

    async def mobile_page(_request: Request):
        return FileResponse(ui_dir / "mobile.html")

    app = Starlette(routes=[
        Route("/icon.png", icon),
        Route("/mobile", mobile_page),
        WebSocketRoute("/ws", socket),
        WebSocketRoute("/mobile/ws", socket),
        Route("/api/bootstrap", bootstrap),
        Route("/api/boards/{board}", list_cards),
        Route("/api/boards/{board}/cards", create_card, methods=["POST"]),
        Route("/api/boards/{board}/move", move_cards, methods=["POST"]),
        # The three routes below a card come first, because a card id may itself hold a slash.
        Route("/api/boards/{board}/cards/{card_id:path}/note", read_note),
        Route("/api/boards/{board}/cards/{card_id:path}/open", open_folder, methods=["POST"]),
        Route("/api/boards/{board}/cards/{card_id:path}/title", fetch_card_title, methods=["POST"]),
        Route("/api/boards/{board}/cards/{card_id:path}", read_card),
        Route("/api/boards/{board}/cards/{card_id:path}", patch_card, methods=["PATCH"]),
        Route("/api/boards/{board}/cards/{card_id:path}", delete_card, methods=["DELETE"]),
        Route("/api/tasks/sync", sync_tasks, methods=["POST"]),
        Route("/api/settings/github", github_settings),
        Route("/api/settings/github", save_github_token, methods=["PUT"]),
        Route("/api/settings/github", clear_github_token, methods=["DELETE"]),
        # Static UI build. Must be last so it never shadows the routes above.
        Mount("/", app=StaticFiles(directory=str(ui_dir), html=True), name="ui"),
    ])
    # A board is a few hundred kilobytes of text, which travels much smaller over a phone tunnel.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    return app
