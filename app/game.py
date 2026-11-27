"""Pure Dare to Spin game logic. No I/O; state is a plain JSON-able dict."""
from __future__ import annotations

import copy
import random
import time

VOWELS = "AEIOU"
VOWEL_COST = 250
MAX_PLAYERS = 6
FREE_PLAY_VALUE = 500
DEFAULT_TURN_SECONDS = 10
MAX_TURN_SECONDS = 300
WAIT_PHASES = ("turn", "consonant", "vowel")  # phases where the host is waiting on the current player
ROW_WIDTHS = [12, 14, 14, 12]
_LAYOUTS = [[1], [1, 2], [1, 2, 3], [0, 1, 2], [0, 1, 2, 3]]

DEFAULT_WEDGE_TEXT = (
    "900, BANKRUPT, 600, 700, 500, 650, LOSE, 800, 500, 900, BANKRUPT, 550, "
    "600, 700, FREE, 500, 650, LOSE, 800, 600, 2500, 500, 700, 600"
)


class GameError(Exception):
    """A rule violation or bad input; message is shown to the host."""


# ---------------------------------------------------------------- helpers
def is_letter(ch: str) -> bool:
    return len(ch) == 1 and "A" <= ch <= "Z"


def parse_wedges(spec) -> list[dict]:
    """'500, BANKRUPT, LOSE, FREE, 900' (or a list) -> wedge dicts."""
    if isinstance(spec, str):
        items = spec.replace("\n", ",").split(",")
    else:
        items = list(spec)
    out = []
    for raw in items:
        t = str(raw).strip().upper().replace("$", "")
        if not t:
            continue
        if t.startswith("BANK"):
            out.append({"type": "bankrupt", "label": "BANKRUPT", "value": 0})
        elif t.startswith("LOSE"):
            out.append({"type": "lose", "label": "LOSE A TURN", "value": 0})
        elif t.startswith("FREE"):
            out.append({"type": "free", "label": "FREE PLAY", "value": FREE_PLAY_VALUE})
        elif t.isdigit() and int(t) > 0:
            out.append({"type": "cash", "label": f"${int(t)}", "value": int(t)})
        else:
            raise GameError(f"Unrecognized wheel wedge: '{raw}'")
    if not 4 <= len(out) <= 36:
        raise GameError("The wheel needs between 4 and 36 wedges")
    if not any(w["type"] == "cash" for w in out):
        raise GameError("The wheel needs at least one cash wedge")
    return out


def _wrap(words: list[str], widths: list[int]):
    lines: list[str] = []
    cur = ""
    for wd in words:
        limit = widths[len(lines)]
        cand = wd if not cur else f"{cur} {wd}"
        if len(cand) <= limit:
            cur = cand
            continue
        if not cur:
            return None  # single word too long for the row
        lines.append(cur)
        if len(lines) >= len(widths) or len(wd) > widths[len(lines)]:
            return None
        cur = wd
    if cur:
        lines.append(cur)
    return lines


def build_layout(phrase: str):
    """Fit a phrase onto the 12/14/14/12 board. Returns 4 rows of chars ('' = blank tile)."""
    words = phrase.upper().split()
    if not words:
        return None
    for rows in _LAYOUTS:
        lines = _wrap(words, [ROW_WIDTHS[i] for i in rows])
        if lines is None:
            continue
        grid = [[""] * w for w in ROW_WIDTHS]
        for ri, line in zip(rows, lines):
            pad = (ROW_WIDTHS[ri] - len(line)) // 2
            for k, ch in enumerate(line):
                grid[ri][pad + k] = "" if ch == " " else ch
        return grid
    return None


def default_settings() -> dict:
    return {
        "volume": 0.7,
        "muted": False,
        "turn_timer": DEFAULT_TURN_SECONDS,  # seconds a player gets to act; 0 = no timer
        "camera": {"enabled": True, "device_id": "", "mirror": True},
    }


def fresh_state() -> dict:
    return {
        "players": [],
        "turn": 0,
        "phase": "idle",  # idle | turn | consonant | vowel | solving | round_over
        "round": 0,
        "puzzle": None,  # {id, category, hint, phrase, grid}
        "used": [],
        "revealed_all": False,
        "hint_visible": False,
        "wedges": parse_wedges(DEFAULT_WEDGE_TEXT),
        "wedge": None,  # index of the wedge the wheel last landed on
        "free": False,
        "spin": None,  # {seq, index, turns, offset, duration}
        "spin_seq": 0,
        "spin_ends_at": 0.0,
        "events": [],
        "seq": 0,
        "act_seq": 0,  # bumped by every state-changing action (a new action restarts the turn timer)
        "idle_timeouts": 0,  # consecutive turns lost to the timer with no host/player action in between
        "timer_start": None,  # server time the current turn timer started (None = no timer running)
        "message": "Add players and start a puzzle",
        "settings": default_settings(),
    }


class Game:
    def __init__(self, state: dict | None = None, rng: random.Random | None = None):
        self.s = fresh_state()
        if state:
            settings = {**default_settings(), **state.get("settings", {})}
            settings["camera"] = {**default_settings()["camera"], **state.get("settings", {}).get("camera", {})}
            self.s.update(state)
            self.s["settings"] = settings
        self.rng = rng or random.Random()
        self.now = time.time
        self._undo: list[dict] = []
        self._timer_sig = None

    # ------------------------------------------------------------ internals
    def _snap(self, reset_idle: bool = True):
        self._undo.append(copy.deepcopy(self.s))
        del self._undo[:-50]
        self.s["act_seq"] += 1
        if reset_idle:
            self.s["idle_timeouts"] = 0

    def _event(self, type_: str, **data):
        self.s["seq"] += 1
        self.s["events"].append({"seq": self.s["seq"], "type": type_, **data})
        del self.s["events"][:-20]

    @property
    def player(self) -> dict:
        return self.s["players"][self.s["turn"]]

    def _next_player(self):
        self.s["turn"] = (self.s["turn"] + 1) % len(self.s["players"])

    def _check_idx(self, index: int):
        if not 0 <= index < len(self.s["players"]):
            raise GameError("No such player")

    def _require_puzzle_live(self):
        if self.s["phase"] in ("idle", "round_over"):
            raise GameError("Start a puzzle first" if self.s["phase"] == "idle" else "Round is over - start a new puzzle")

    def _require_not_spinning(self):
        if self.now() < self.s["spin_ends_at"]:
            raise GameError("The wheel is still spinning")

    def _phrase_letters(self) -> set[str]:
        return {c for c in self.s["puzzle"]["phrase"] if is_letter(c)}

    def _hidden_letters(self) -> set[str]:
        return self._phrase_letters() - set(self.s["used"])

    # ------------------------------------------------------------- players
    def add_player(self, name: str = ""):
        if len(self.s["players"]) >= MAX_PLAYERS:
            raise GameError(f"Max {MAX_PLAYERS} players")
        name = name.strip()[:16] or f"Player {len(self.s['players']) + 1}"
        self._snap()
        self.s["players"].append({"name": name, "round": 0, "total": 0})

    def remove_player(self, index: int):
        self._check_idx(index)
        self._snap()
        del self.s["players"][index]
        if index < self.s["turn"]:
            self.s["turn"] -= 1
        if self.s["turn"] >= len(self.s["players"]):
            self.s["turn"] = 0

    def rename_player(self, index: int, name: str):
        self._check_idx(index)
        self._snap()
        self.s["players"][index]["name"] = name.strip()[:16] or self.s["players"][index]["name"]

    def set_score(self, index: int, round: int | None = None, total: int | None = None):  # noqa: A002
        self._check_idx(index)
        self._snap()
        p = self.s["players"][index]
        if round is not None:
            p["round"] = int(round)
        if total is not None:
            p["total"] = int(total)

    def set_turn(self, index: int):
        self._check_idx(index)
        self._snap()
        self.s["turn"] = index
        if self.s["phase"] in ("consonant", "vowel", "solving"):
            self.s["phase"] = "turn"
        self.s["message"] = f"{self.player['name']}'s turn"

    def reset_scores(self):
        self._snap()
        for p in self.s["players"]:
            p["round"] = p["total"] = 0

    # -------------------------------------------------------------- puzzle
    def new_puzzle(self, puzzle: dict):
        if not self.s["players"]:
            raise GameError("Add at least one player first")
        grid = build_layout(puzzle["phrase"])
        if grid is None:
            raise GameError("That phrase does not fit on the board")
        self._snap()
        s = self.s
        s["round"] += 1
        s["puzzle"] = {
            "id": puzzle["id"],
            "category": puzzle.get("category", ""),
            "hint": puzzle.get("hint", ""),
            "phrase": puzzle["phrase"].upper(),
            "grid": grid,
        }
        s["used"] = []
        s["revealed_all"] = False
        s["hint_visible"] = False
        s["wedge"] = None
        s["free"] = False
        s["phase"] = "turn"
        for p in s["players"]:
            p["round"] = 0
        s["turn"] = (s["round"] - 1) % len(s["players"])
        s["message"] = f"{self.player['name']}, spin the wheel!"
        self._event("new_puzzle")

    def show_hint(self, visible: bool = True):
        self._snap()
        self.s["hint_visible"] = bool(visible)

    def reveal_all(self):
        self._require_puzzle_live()
        self._snap()
        self.s["revealed_all"] = True
        self.s["phase"] = "round_over"
        self.s["message"] = "The puzzle is revealed"
        self._event("reveal_all")

    # --------------------------------------------------------------- turns
    def spin(self, index: int | None = None):
        self._require_puzzle_live()
        self._require_not_spinning()
        if self.s["phase"] != "turn":
            raise GameError("Finish the current action first")
        if not any(c not in VOWELS for c in self._hidden_letters()):
            raise GameError("No consonants left - buy a vowel or solve")
        n = len(self.s["wedges"])
        if index is None:
            index = self.rng.randrange(n)
        if not 0 <= index < n:
            raise GameError("Bad wedge index")
        self._snap()
        s = self.s
        s["spin_seq"] += 1
        duration = round(self.rng.uniform(5.5, 7.5), 2)
        s["spin"] = {
            "seq": s["spin_seq"],
            "index": index,
            "turns": self.rng.randint(4, 6),
            "offset": round(self.rng.uniform(-0.35, 0.35), 3),
            "duration": duration,
        }
        s["spin_ends_at"] = self.now() + duration + 0.6
        s["wedge"] = index
        w = s["wedges"][index]
        name = self.player["name"]
        s["free"] = False
        if w["type"] == "cash":
            s["phase"] = "consonant"
            s["message"] = f"{name}: {w['label']} - pick a consonant"
        elif w["type"] == "free":
            s["phase"] = "consonant"
            s["free"] = True
            s["message"] = f"{name}: FREE PLAY - pick any letter!"
            self._event("free_play")
        elif w["type"] == "bankrupt":
            self.player["round"] = 0
            self._next_player()
            s["phase"] = "turn"
            s["message"] = f"BANKRUPT! {name} loses everything. {self.player['name']}'s turn"
            self._event("bankrupt")
        else:  # lose a turn
            self._next_player()
            s["phase"] = "turn"
            s["message"] = f"Lose a turn! {self.player['name']}'s turn"
            self._event("lose_turn")

    def buy_vowel(self):
        self._require_puzzle_live()
        self._require_not_spinning()
        if self.s["phase"] != "turn":
            raise GameError("Finish the current action first")
        if self.player["round"] < VOWEL_COST:
            raise GameError(f"Not enough money - a vowel costs ${VOWEL_COST}")
        if not any(c in VOWELS for c in self._hidden_letters()):
            raise GameError("No vowels left in the puzzle")
        self._snap()
        self.s["phase"] = "vowel"
        self.s["message"] = f"{self.player['name']} buys a vowel (${VOWEL_COST})"

    def guess(self, letter: str):
        letter = (letter or "").strip().upper()
        if not is_letter(letter):
            raise GameError("Enter a single letter A-Z")
        self._require_puzzle_live()
        self._require_not_spinning()
        s = self.s
        phase = s["phase"]
        if phase not in ("consonant", "vowel"):
            raise GameError("Spin the wheel or buy a vowel before guessing a letter")
        if letter in s["used"]:
            raise GameError(f"{letter} was already called")
        is_vowel = letter in VOWELS
        if phase == "consonant" and is_vowel and not s["free"]:
            raise GameError("Pick a consonant (or buy a vowel instead)")
        if phase == "vowel" and not is_vowel:
            raise GameError("Pick a vowel")

        self._snap()
        s["used"].append(letter)
        count = s["puzzle"]["phrase"].count(letter)
        p = self.player
        name = p["name"]
        if phase == "vowel":
            p["round"] -= VOWEL_COST
            self._event("vowel", letter=letter, count=count)
        if count:
            if phase == "consonant" and not is_vowel:
                wedge = s["wedges"][s["wedge"]]
                gain = wedge["value"] * count
                p["round"] += gain
                s["message"] = f"{count} {letter}{'s' if count > 1 else ''}! {name} earns ${gain}"
            else:
                s["message"] = f"{count} {letter}{'s' if count > 1 else ''}! {name} keeps the turn"
            self._event("letter", letter=letter, count=count)
            s["phase"] = "turn"
            s["free"] = False
            if not self._hidden_letters():
                s["message"] += " - the board is full, solve it!"
        else:
            self._event("miss", letter=letter)
            if phase == "consonant" and s["free"]:
                s["message"] = f"No {letter}. Free play - {name} keeps the turn"
            else:
                self._next_player()
                s["message"] = f"No {letter}. {self.player['name']}'s turn"
            s["phase"] = "turn"
            s["free"] = False

    def solve_start(self):
        self._require_puzzle_live()
        self._require_not_spinning()
        if self.s["phase"] != "turn":
            raise GameError("Finish the current action first")
        self._snap()
        self.s["phase"] = "solving"
        self.s["message"] = f"{self.player['name']} is solving the puzzle..."

    def solve_result(self, correct: bool):
        if self.s["phase"] != "solving":
            raise GameError("Nobody is solving right now")
        self._snap()
        s = self.s
        name = self.player["name"]
        if correct:
            gained = self.player["round"]
            self.player["total"] += gained
            s["revealed_all"] = True
            s["phase"] = "round_over"
            s["message"] = f"{name} solved it! +${gained}"
            self._event("solve")
        else:
            self._event("miss", letter="")
            self._next_player()
            s["phase"] = "turn"
            s["message"] = f"Sorry {name}. {self.player['name']}'s turn"

    def cancel(self):
        if self.s["phase"] not in ("vowel", "solving"):
            raise GameError("Nothing to cancel")
        self._snap()
        self.s["phase"] = "turn"
        self.s["message"] = f"{self.player['name']}'s turn"

    def pass_turn(self):
        self._require_puzzle_live()
        self._snap()
        self._next_player()
        self.s["phase"] = "turn"
        self.s["free"] = False
        self.s["message"] = f"{self.player['name']}'s turn"

    # ------------------------------------------------------------- misc
    def sfx(self, name: str):
        self._event("sfx", name=str(name))

    def set_wedges(self, text):
        wedges = parse_wedges(text)
        self._snap()
        self.s["wedges"] = wedges
        self.s["wedge"] = None
        self.s["spin"] = None

    def set_settings(self, volume=None, muted=None, camera=None, turn_timer=None):
        st = self.s["settings"]
        if turn_timer is not None:
            try:
                st["turn_timer"] = max(0, min(MAX_TURN_SECONDS, int(turn_timer)))
            except (TypeError, ValueError):
                raise GameError("Turn timer must be a number of seconds (0 turns it off)")
        if volume is not None:
            st["volume"] = max(0.0, min(1.0, float(volume)))
        if muted is not None:
            st["muted"] = bool(muted)
        if camera:
            st["camera"].update({k: camera[k] for k in ("enabled", "device_id", "mirror") if k in camera})

    def undo(self):
        if not self._undo:
            raise GameError("Nothing to undo")
        prev = self._undo.pop()
        keep = {k: self.s[k] for k in ("settings", "wedges", "events", "seq", "spin_seq", "spin", "spin_ends_at")}
        self.s = prev
        self.s.update(keep)
        self.s["spin_ends_at"] = 0.0
        self._timer_sig = None  # always give the restored player a fresh clock
        self.s["message"] = "Undid the last action"

    # ------------------------------------------------------------ what the player can do
    def choices(self) -> dict:
        """What the current player may do right now, for the on-screen 'your options' panel.

        Each option has a state: 'ok' (available), 'no' (not available now) or 'info' (just a prompt).
        """
        s = self.s
        phase = s["phase"]

        def info(i, label):
            return {"id": i, "label": label, "state": "info"}

        if phase == "idle":
            return {"who": None, "turn": None, "options": [info("wait", "WAITING FOR A PUZZLE")]}
        if phase == "round_over":
            return {"who": None, "turn": None, "options": [info("over", "ROUND OVER")]}
        p = self.player
        if phase == "turn":
            hidden = self._hidden_letters()
            can_spin = any(c not in VOWELS for c in hidden)
            can_vowel = p["round"] >= VOWEL_COST and any(c in VOWELS for c in hidden)

            def opt(i, label, ok):
                return {"id": i, "label": label if ok else label + " \u2715", "state": "ok" if ok else "no"}

            options = [opt("spin", "SPIN", can_spin), opt("vowel", f"BUY A VOWEL ${VOWEL_COST}", can_vowel),
                       opt("solve", "SOLVE", True)]
        elif phase == "consonant":
            if s["free"]:
                options = [info("consonant", "ANY LETTER - FREE PLAY!")]
            else:
                wedge = s["wedges"][s["wedge"]]
                options = [info("consonant", f"CALL A CONSONANT - {wedge['label']} EACH")]
        elif phase == "vowel":
            options = [info("vowel", f"CALL A VOWEL (${VOWEL_COST})")]
        else:  # solving
            options = [info("solve", "SOLVE THE PUZZLE!")]
        return {"who": p["name"], "turn": s["turn"], "options": options}

    # ------------------------------------------------------------ turn timer
    def sync_timer(self):
        """(Re)start the turn timer whenever a new action has put us in a waiting phase.

        Idempotent: it only does anything when the action counter, phase, player or timer length changed.
        The timer starts once the wheel has stopped spinning.
        """
        s = self.s
        secs = s["settings"]["turn_timer"]
        sig = (s["act_seq"], s["phase"], s["turn"], secs)
        if sig == self._timer_sig:
            return
        self._timer_sig = sig
        if secs > 0 and s["phase"] in WAIT_PHASES and not self.timer_paused():
            s["timer_start"] = max(self.now(), s["spin_ends_at"])
        else:
            s["timer_start"] = None

    def _idle_limit(self) -> int:
        return max(2, len(self.s["players"]))

    def timer_paused(self) -> bool:
        """True once a full round of turns has timed out with nobody acting: stop nagging until the host acts."""
        s = self.s
        return s["settings"]["turn_timer"] > 0 and s["phase"] in WAIT_PHASES and s["idle_timeouts"] >= self._idle_limit()

    def timed_out(self) -> bool:
        self.sync_timer()
        start = self.s["timer_start"]
        return start is not None and self.now() >= start + self.s["settings"]["turn_timer"]

    def timeout(self):
        """The turn timer ran out: the current player loses the turn."""
        s = self.s
        if s["phase"] not in WAIT_PHASES:
            raise GameError("Nobody is on the clock")
        self._snap(reset_idle=False)
        s["idle_timeouts"] += 1
        name = self.player["name"]
        self._next_player()
        s["phase"] = "turn"
        s["free"] = False
        if len(s["players"]) == 1:
            s["message"] = f"Time's up, {name}! Still your turn"
        else:
            s["message"] = f"Time's up! {name} loses the turn. {self.player['name']}'s turn"
        if self.timer_paused():
            s["message"] += " (timer paused until the host acts)"
        self._event("timeout")

    def _timer_view(self):
        start = self.s["timer_start"]
        if start is None:
            return None
        secs = self.s["settings"]["turn_timer"]
        return {"id": int(start * 1000), "seconds": secs, "left": round(max(0.0, start + secs - self.now()), 2)}

    # ----------------------------------------------------------- views
    def _board(self) -> list:
        p = self.s["puzzle"]
        if not p:
            return []
        rows = []
        for row in p["grid"]:
            out = []
            for ch in row:
                if ch == "":
                    out.append({"c": "", "s": "off"})
                elif is_letter(ch):
                    shown = self.s["revealed_all"] or ch in self.s["used"]
                    out.append({"c": ch if shown else "", "s": "shown" if shown else "hidden"})
                else:
                    out.append({"c": ch, "s": "shown"})
            rows.append(out)
        return rows

    def public_state(self) -> dict:
        self.sync_timer()
        s = self.s
        p = s["puzzle"]
        return {
            "players": s["players"],
            "turn": s["turn"],
            "phase": s["phase"],
            "round": s["round"],
            "puzzle_id": p["id"] if p else None,
            "category": p["category"] if p else "",
            "hint": p["hint"] if p and s["hint_visible"] else "",
            "board": self._board(),
            "used": s["used"],
            "wedges": [{"label": w["label"], "type": w["type"]} for w in s["wedges"]],
            "wedge": s["wedge"],
            "spin": s["spin"],
            "events": s["events"],
            "message": s["message"],
            "settings": s["settings"],
            "timer": self._timer_view(),
            "free": s["free"],
            "choices": self.choices(),
        }

    def admin_state(self, puzzles: list[dict] | None = None) -> dict:
        d = self.public_state()
        p = self.s["puzzle"]
        d.update(
            phrase=p["phrase"] if p else "",
            full_hint=p["hint"] if p else "",
            hint_visible=self.s["hint_visible"],
            free=self.s["free"],
            can_undo=bool(self._undo),
            timer_paused=self.timer_paused(),
            spin_left=max(0.0, self.s["spin_ends_at"] - self.now()),
            wedge_text=", ".join(w["label"].replace("$", "") if w["type"] == "cash" else w["type"].upper()
                                 for w in self.s["wedges"]),
            vowel_cost=VOWEL_COST,
            puzzles=puzzles or [],
        )
        return d
