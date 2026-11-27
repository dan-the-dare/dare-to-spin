"""JSON persistence for the puzzle list and the game state."""
from __future__ import annotations

import json
import os
import random
import uuid
from pathlib import Path

from . import i18n
from .game import build_layout, normalize_phrase

SEED_PUZZLES = """\
Phrase | A PIECE OF CAKE | Something very easy
Phrase | BREAK THE ICE | Start a conversation
Phrase | ACTIONS SPEAK LOUDER THAN WORDS
Phrase | THE EARLY BIRD CATCHES THE WORM
Food & Drink | CHICKEN PARMESAN
Food & Drink | A WARM CUP OF COFFEE
Place | THE GRAND CANYON
Landmark | THE EIFFEL TOWER
Title | THE WIZARD OF OZ
Title | BACK TO THE FUTURE
Event | FIREWORKS ON THE FOURTH OF JULY
Around the House | VACUUM CLEANER
Occupation | SOFTWARE ENGINEER
Fun & Games | MONOPOLY
Song | HAPPY BIRTHDAY TO YOU
Thing | A VIDEO CALL WITH FRIENDS
Frase | PAN COMIDO | Algo muy fácil | es
Frase | ROMPER EL HIELO | Empezar una conversación | es
Frase | A MAL TIEMPO BUENA CARA | | es
Frase | MÁS VALE TARDE QUE NUNCA | | es
Comida y bebida | POLLO CON ARROZ | | es
Comida y bebida | UNA TAZA DE CAFÉ CALIENTE | | es
Lugar | MACHU PICCHU | | es
Título | EL REY LEÓN | | es
Título | CIEN AÑOS DE SOLEDAD | | es
Ocupación | INGENIERO DE SOFTWARE | | es
Canción | CUMPLEAÑOS FELIZ | | es
Cosa | UNA VIDEOLLAMADA CON AMIGOS | | es
"""


def atomic_write(path: Path, text: str):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.puzzle_path = self.dir / "puzzles.json"
        self.game_path = self.dir / "game.json"
        self.puzzles: list[dict] = []
        if self.puzzle_path.exists():
            try:
                self.puzzles = json.loads(self.puzzle_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.puzzles = []
        else:
            self.bulk_add(SEED_PUZZLES)

    # ------------------------------------------------------------ puzzles
    def _save(self):
        atomic_write(self.puzzle_path, json.dumps(self.puzzles, indent=2))

    @staticmethod
    def _clean(phrase: str) -> str:
        return normalize_phrase(phrase)

    def bulk_add(self, text: str, default_lang: str = "en") -> tuple[int, list[str]]:
        """Lines of 'Category | PHRASE | optional hint | optional language (en/es)'. Returns (added, errors)."""
        added, errors = 0, []
        for n, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2 or not parts[1]:
                errors.append(f"Line {n}: expected 'Category | PHRASE | hint' - {line[:40]}")
                continue
            try:
                lang = i18n.norm_puzzle_lang(parts[3] if len(parts) > 3 and parts[3] else default_lang)
            except ValueError as e:
                errors.append(f"Line {n}: {e}")
                continue
            phrase = self._clean(parts[1])
            if build_layout(phrase) is None:
                errors.append(f"Line {n}: doesn't fit on the board - {phrase[:40]}")
                continue
            self.puzzles.append({
                "id": uuid.uuid4().hex[:8],
                "category": parts[0][:40],
                "phrase": phrase,
                "hint": parts[2] if len(parts) > 2 else "",
                "lang": lang,
                "used": False,
            })
            added += 1
        if added:
            self._save()
        return added, errors

    def update(self, pid: str, **fields) -> dict:
        p = self.get(pid)
        if "phrase" in fields:
            phrase = self._clean(str(fields["phrase"]))
            if build_layout(phrase) is None:
                raise ValueError("That phrase doesn't fit on the board")
            p["phrase"] = phrase
        if "lang" in fields:
            p["lang"] = i18n.norm_puzzle_lang(fields["lang"])
        for k in ("category", "hint"):
            if k in fields:
                p[k] = str(fields[k]).strip()
        if "used" in fields:
            p["used"] = bool(fields["used"])
        self._save()
        return p

    def get(self, pid: str) -> dict:
        for p in self.puzzles:
            if p["id"] == pid:
                return p
        raise ValueError("No such puzzle")

    def delete(self, pid: str):
        self.get(pid)
        self.puzzles = [p for p in self.puzzles if p["id"] != pid]
        self._save()

    def delete_all(self):
        self.puzzles = []
        self._save()

    def reset_used(self):
        for p in self.puzzles:
            p["used"] = False
        self._save()

    def pick(self, pid: str | None = None, random_pick: bool = False, language: str = "spanglish") -> dict:
        """Next puzzle. In English or Spanish mode only puzzles in that language; Spanglish mode uses both."""
        if pid:
            return self.get(pid)
        unused = [p for p in self.puzzles if not p["used"] and language in ("spanglish", p.get("lang", "en"))]
        if not unused:
            raise ValueError("No unused puzzles left"
                             + ("" if language == "spanglish" else f" in {'English' if language == 'en' else 'Spanish'}")
                             + " - add more or reset the used flags")
        return random.choice(unused) if random_pick else unused[0]

    def mark_used(self, pid: str):
        self.get(pid)["used"] = True
        self._save()

    # --------------------------------------------------------- game state
    def load_game(self) -> dict | None:
        try:
            return json.loads(self.game_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save_game(self, state: dict):
        atomic_write(self.game_path, json.dumps(state))
