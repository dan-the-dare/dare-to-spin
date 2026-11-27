"""Game event log: one JSON object per line in data/logs/game.log (rotated).

Every host action, rejected action, error, puzzle-list change and client connection is recorded with a
compact snapshot of the game state, so a game can be replayed/debugged afterwards. Logging never raises:
a logging problem must not break a live game.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import datetime, timezone
from pathlib import Path

LOGGER_NAME = "dare_to_spin.game"
MAX_BYTES = 2_000_000
BACKUPS = 5


def setup(data_dir: Path) -> Path:
    """Attach a rotating JSONL file handler (replacing any previous one). Returns the log path."""
    log_dir = Path(data_dir) / "logs"
    path = log_dir / "game.log"
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return path


def snapshot(game) -> dict:
    """Compact, debugging-oriented view of the current game state."""
    s = game.s
    p = s["puzzle"]
    wedge = s["wedges"][s["wedge"]]["label"] if s["wedge"] is not None and s["wedge"] < len(s["wedges"]) else None
    snap = {
        "round": s["round"],
        "phase": s["phase"],
        "turn": s["turn"],
        "player": s["players"][s["turn"]]["name"] if s["players"] else None,
        "players": [[x["name"], x["round"], x["total"]] for x in s["players"]],
        "puzzle": {"id": p["id"], "category": p["category"], "phrase": p["phrase"]} if p else None,
        "used": "".join(s["used"]),
        "wedge": wedge,
        "free": s["free"],
        "timer_frozen": s["timer_frozen"],
        "puzzles_today": game.puzzles_today(),
        "fun": s["fun"] if s["phase"] == "fun" else None,
        "message": s["message"],
    }
    if s.get("spin"):
        snap["spin"] = {k: s["spin"][k] for k in ("seq", "index", "turns", "offset", "duration")}
    return snap


def log(event: str, **fields):
    try:
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "event": event, **fields}
        logging.getLogger(LOGGER_NAME).info(json.dumps(rec, default=str, ensure_ascii=False))
    except Exception:  # never let logging break the game
        pass


def logger_exception(kind, args, exc: BaseException, state: dict):
    """Log an unexpected error with its traceback."""
    import traceback
    log("action_error", type=kind, args=args, error=repr(exc), state=state,
        traceback="".join(traceback.format_exception(exc)))


def tail(path: Path, lines: int = 200) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return "".join(f.readlines()[-lines:])
    except OSError:
        return ""
