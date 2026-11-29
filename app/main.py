"""Dare to Spell server: game API, websocket push, admin + display pages."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import gamelog
from .game import Game, GameError
from .store import Store

STATIC = Path(__file__).parent / "static"
DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"

# Game methods the admin page may call via POST /api/action
ACTIONS = {
    "add_player", "remove_player", "rename_player", "set_score", "set_turn", "reset_scores",
    "spin", "buy_vowel", "guess", "solve_start", "solve_result", "cancel", "pass_turn",
    "fun_done", "pause_timer", "resume_timer", "reveal_all", "show_hint", "sfx", "set_settings", "undo", "reset_puzzles_today", "new_game",
}
NO_CACHE = {"Cache-Control": "no-store"}


def create_app(data_dir: Path | str | None = None) -> FastAPI:
    store = Store(Path(data_dir or os.environ.get("WOF_DATA_DIR") or DEFAULT_DATA))
    game = Game(store.load_game())
    log_path = gamelog.setup(store.dir)
    gamelog.log("startup", puzzles=len(store.puzzles), resumed=bool(store.load_game()), state=gamelog.snapshot(game))
    clients: list[tuple[WebSocket, str]] = []
    @contextlib.asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(timer_loop())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Dare to Spell", lifespan=lifespan)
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

    async def timer_tick() -> bool:
        """If the current player's time is up, end their turn. Returns True when a turn was lost."""
        if not game.timed_out():
            return False
        game.timeout()
        gamelog.log("timeout", state=gamelog.snapshot(game))
        await broadcast()
        return True

    async def timer_loop():
        while True:
            await asyncio.sleep(0.1)
            try:
                await timer_tick()
            except Exception as e:  # keep the loop alive no matter what
                gamelog.logger_exception("timeout", {}, e, gamelog.snapshot(game))

    app.state.timer_tick = timer_tick

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket, role: str = "display"):
        await ws.accept()
        clients.append((ws, "admin" if role == "admin" else "display"))
        gamelog.log("client_connected", role=role, clients=len(clients))
        try:
            await ws.send_text(json.dumps(view(role)))
            while True:
                await ws.receive_text()  # clients only listen; this detects disconnects
        except WebSocketDisconnect:
            pass
        finally:
            clients[:] = [c for c in clients if c[0] is not ws]
            gamelog.log("client_disconnected", role=role, clients=len(clients))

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

    class FreshStatic(StaticFiles):
        """Always revalidate scripts/styles, so the display window never runs a stale copy after an update."""

        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache"
            return response

    app.mount("/static", FreshStatic(directory=STATIC), name="static")

    # --------------------------------------------------------------- API
    @app.get("/api/state")
    async def get_state():
        return game.admin_state(store.puzzles)

    @app.post("/api/action")
    async def action(body: dict = Body(...)):
        kind = body.pop("type", None)
        args = dict(body)
        try:
            if kind == "new_puzzle":
                puzzle = store.pick(body.get("id"), bool(body.get("random")))
                game.new_puzzle(puzzle)
                store.mark_used(puzzle["id"])
            elif kind in ACTIONS:
                getattr(game, kind)(**body)
            else:
                raise GameError(f"Unknown action '{kind}'")
        except (GameError, ValueError, TypeError) as e:
            msg = f"Bad arguments: {e}" if isinstance(e, TypeError) else str(e)
            gamelog.log("action_rejected", type=kind, args=args, error=msg, state=gamelog.snapshot(game))
            return JSONResponse({"error": msg}, status_code=400)
        except Exception as e:
            gamelog.logger_exception(kind, args, e, gamelog.snapshot(game))
            return JSONResponse({"error": "Internal error - see the game log"}, status_code=500)
        game.sync_timer()  # start the new player's clock right now, not whenever someone next looks
        gamelog.log("action", type=kind, args=args, state=gamelog.snapshot(game))
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/bulk")
    async def puzzles_bulk(body: dict = Body(...)):
        try:
            added, errors = store.bulk_add(str(body.get("text", "")), str(body.get("lang") or "en"))
        except ValueError as e:
            raise HTTPException(400, str(e))
        gamelog.log("puzzles_bulk_add", added=added, errors=len(errors), total=len(store.puzzles))
        await broadcast()
        return {"added": added, "errors": errors}

    @app.put("/api/puzzles/{pid}")
    async def puzzles_update(pid: str, body: dict = Body(...)):
        try:
            p = store.update(pid, **body)
        except ValueError as e:
            gamelog.log("puzzle_update_rejected", id=pid, fields=body, error=str(e))
            raise HTTPException(400, str(e))
        gamelog.log("puzzle_update", id=pid, fields=body)
        await broadcast()
        return p

    @app.delete("/api/puzzles/{pid}")
    async def puzzles_delete(pid: str):
        try:
            store.delete(pid)
        except ValueError as e:
            raise HTTPException(404, str(e))
        gamelog.log("puzzle_delete", id=pid)
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/reset_used")
    async def puzzles_reset():
        store.reset_used()
        gamelog.log("puzzles_reset_used")
        await broadcast()
        return {"ok": True}

    @app.post("/api/puzzles/delete_all")
    async def puzzles_delete_all():
        store.delete_all()
        gamelog.log("puzzles_delete_all")
        await broadcast()
        return {"ok": True}

    @app.get("/api/log")
    async def get_log(lines: int = 300):
        return PlainTextResponse(gamelog.tail(log_path, max(1, min(lines, 5000))), headers=NO_CACHE)

    @app.get("/api/puzzles/export")
    async def puzzles_export():
        text = "\n".join(
            " | ".join([p["category"], p["phrase"]] + ([p["hint"]] if p["hint"] or p.get("lang", "en") != "en" else [])
                       + ([p["lang"]] if p.get("lang", "en") != "en" else []))
            for p in store.puzzles
        )
        return JSONResponse({"text": text}, headers={"Content-Disposition": 'attachment; filename="puzzles.json"'})

    return app


def main():
    import uvicorn

    ap = argparse.ArgumentParser(description="Dare to Spell - a plinko word game for video calls")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to control from a phone/another PC")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    print(f"\n  Admin:   http://localhost:{args.port}/admin\n  Display: http://localhost:{args.port}/display  (open it with display.bat and capture that window)\n")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
