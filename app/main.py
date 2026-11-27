"""Dare to Spin server: game API, websocket push, admin + display pages."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .game import Game, GameError
from .store import Store

STATIC = Path(__file__).parent / "static"
DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"

# Game methods the admin page may call via POST /api/action
ACTIONS = {
    "add_player", "remove_player", "rename_player", "set_score", "set_turn", "reset_scores",
    "spin", "buy_vowel", "guess", "solve_start", "solve_result", "cancel", "pass_turn",
    "reveal_all", "show_hint", "sfx", "set_wedges", "set_settings", "undo",
}
NO_CACHE = {"Cache-Control": "no-store"}


def create_app(data_dir: Path | str | None = None) -> FastAPI:
    store = Store(Path(data_dir or os.environ.get("WOF_DATA_DIR") or DEFAULT_DATA))
    game = Game(store.load_game())
    clients: list[tuple[WebSocket, str]] = []
    app = FastAPI(title="Dare to Spin")
    app.state.game, app.state.store = game, store

    def view(role: str) -> dict:
        if role == "admin":
            return {"type": "state", **game.admin_state(store.puzzles)}
        return {"type": "state", **game.public_state()}

    async def broadcast():
        store.save_game(game.s)
        for ws, role in list(clients):
            try:
                await ws.send_text(json.dumps(view(role)))
            except Exception:
                clients[:] = [c for c in clients if c[0] is not ws]

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket, role: str = "display"):
        await ws.accept()
        clients.append((ws, "admin" if role == "admin" else "display"))
        try:
            await ws.send_text(json.dumps(view(role)))
            while True:
                await ws.receive_text()  # clients only listen; this detects disconnects
        except WebSocketDisconnect:
            pass
        finally:
            clients[:] = [c for c in clients if c[0] is not ws]

    # ------------------------------------------------------------- pages
    @app.get("/")
    async def root():
        return RedirectResponse("/admin")

    @app.get("/admin")
    async def admin_page():
        return FileResponse(STATIC / "admin.html", headers=NO_CACHE)

    @app.get("/display")
    async def display_page():
        return FileResponse(STATIC / "display.html", headers=NO_CACHE)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # --------------------------------------------------------------- API
    @app.get("/api/state")
    async def get_state():
        return game.admin_state(store.puzzles)

    @app.post("/api/action")
    async def action(body: dict = Body(...)):
        kind = body.pop("type", None)
        try:
            if kind == "new_puzzle":
                puzzle = store.pick(body.get("id"), bool(body.get("random")))
                game.new_puzzle(puzzle)
                store.mark_used(puzzle["id"])
            elif kind in ACTIONS:
                getattr(game, kind)(**body)
            else:
                raise GameError(f"Unknown action '{kind}'")
        except (GameError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        except TypeError as e:
            return JSONResponse({"error": f"Bad arguments: {e}"}, status_code=400)
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/bulk")
    async def puzzles_bulk(body: dict = Body(...)):
        added, errors = store.bulk_add(str(body.get("text", "")))
        await broadcast()
        return {"added": added, "errors": errors}

    @app.put("/api/puzzles/{pid}")
    async def puzzles_update(pid: str, body: dict = Body(...)):
        try:
            p = store.update(pid, **body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        await broadcast()
        return p

    @app.delete("/api/puzzles/{pid}")
    async def puzzles_delete(pid: str):
        try:
            store.delete(pid)
        except ValueError as e:
            raise HTTPException(404, str(e))
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/reset_used")
    async def puzzles_reset():
        store.reset_used()
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/delete_all")
    async def puzzles_delete_all():
        store.delete_all()
        await broadcast()
        return {"ok": True}

    @app.get("/api/puzzles/export")
    async def puzzles_export():
        text = "\n".join(
            " | ".join([p["category"], p["phrase"]] + ([p["hint"]] if p["hint"] else []))
            for p in store.puzzles
        )
        return JSONResponse({"text": text}, headers={"Content-Disposition": 'attachment; filename="puzzles.json"'})

    return app


def main():
    import uvicorn

    ap = argparse.ArgumentParser(description="Dare to Spin - a wheel game for video calls")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to control from a phone/another PC")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    print(f"\n  Admin:   http://localhost:{args.port}/admin\n  Display: http://localhost:{args.port}/display  (open it with display.bat and capture that window)\n")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
