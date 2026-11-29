"""Pure Dare to Spell game logic. No I/O; state is a plain JSON-able dict."""
from __future__ import annotations

import copy
import random
import time
import unicodedata
from datetime import datetime

from . import i18n

VOWELS = "AEIOU"
LETTERS = "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
VOWEL_COST = 250
MAX_PLAYERS = 6
FREE_PLAY_VALUE = 500
DEFAULT_TURN_SECONDS = 20
TIMEOUT_GRACE_SECONDS = 2  # breathing room after a timed-out turn before the next player's clock starts
MAX_TURN_SECONDS = 300
SIGNUP_PLAYERS = 3  # volunteers needed before the first game
WAIT_PHASES = ("turn", "consonant", "vowel")  # phases where the host is waiting on the current player
# "fun" slots: the host does something (sing, take a break, share a fact), then continues by hand
FUN_KINDS = ("karaoke", "recess", "truth")
FUN_SECONDS = {"recess": 120, "karaoke": 90}  # on-screen countdowns; the host continues by hand even after they run out
FUN_ICONS = {"karaoke": "\U0001F3A4", "recess": "\U0001F3B6", "truth": "\U0001F4A1"}
FUN_HOST_NOTES = {  # shown to the host on the admin page
    "karaoke": "The player sings a song for 1:30. The timer is on screen; continue when it ends.",
    "recess": "2-minute break - play some music. The timer is on screen; continue when it ends.",
    "truth": "The player tells a true fact about themselves.",
}
ROW_WIDTHS = [12, 14, 14, 12]
_LAYOUTS = [[1], [1, 2], [1, 2, 3], [0, 1, 2], [0, 1, 2, 3]]

DEFAULT_WEDGE_TEXT = (
    "900, BANKRUPT, 600, KARAOKE, 500, LOSE, 800, 750, 700, FREE, 650, RECESS, "
    "2500, BANKRUPT, 550, TRUTH"
)


class GameError(Exception):
    """A rule violation or bad input; message is shown to the host."""


# ---------------------------------------------------------------- helpers
def is_letter(ch: str) -> bool:
    return len(ch) == 1 and ("A" <= ch <= "Z" or ch == "Ñ")


def normalize_phrase(text: str) -> str:
    """Uppercase, strip accents (Á->A, Ü->U) but keep Ñ as its own letter, drop ¿ and ¡, squeeze spaces."""
    out = []
    for ch in unicodedata.normalize("NFC", str(text).upper()):
        if ch in "¿¡":
            continue
        if ch == "Ñ":
            out.append(ch)
        else:
            out.append("".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)))
    return " ".join("".join(out).split())


def parse_wedges(spec) -> list[dict]:
    """'500, BANKRUPT, LOSE, FREE, KARAOKE, 900' (or a list) -> wedge dicts."""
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
            out.append({"type": "bankrupt", "label": "LOSE IT ALL", "value": 0})
        elif t.startswith("LOSE"):
            out.append({"type": "lose", "label": "LOSE A TURN", "value": 0})
        elif t.startswith("FREE"):
            out.append({"type": "free", "label": "FREE PLAY", "value": FREE_PLAY_VALUE})
        elif t.startswith("KARAOKE"):
            out.append({"type": "karaoke", "label": "KARAOKE", "value": 0})
        elif t.startswith("PINBALL"):  # retired space: boards saved with it get a plain points slot
            out.append({"type": "cash", "label": "750", "value": 750})
        elif t.startswith(("RECESS", "RECREO")):
            out.append({"type": "recess", "label": "RECESS", "value": 0})
        elif t.startswith(("TRUTH", "VERDAD")):
            out.append({"type": "truth", "label": "TRUTH", "value": 0})
        elif t.isdigit() and int(t) > 0:
            out.append({"type": "cash", "label": str(int(t)), "value": int(t)})
        else:
            raise GameError(f"Unrecognized plinko slot: '{raw}'")
    if not 4 <= len(out) <= 36:
        raise GameError("The board needs between 4 and 36 slots")
    if not any(w["type"] == "cash" for w in out):
        raise GameError("The board needs at least one points slot")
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
    }


def fresh_state() -> dict:
    return {
        "players": [],
        "turn": 0,
        "starter": 0,  # who spun first this puzzle; the next puzzle starts with the player after them
        "phase": "signup",  # signup (first game, waiting for volunteers) | idle | turn | consonant | vowel | solving | round_over
        "round": 0,
        "puzzle": None,  # {id, category, hint, lang, phrase, grid}
        "used": [],
        "revealed_all": False,
        "hint_visible": False,
        "wedges": parse_wedges(DEFAULT_WEDGE_TEXT),
        "wedge": None,  # index of the plinko slot the puck last landed in
        "free": False,
        "chain": False,  # a consonant just scored: the player may keep calling consonants at the same value
        "spin": None,  # {seq, index, seed, duration}: the puck drop; the display builds its path from the seed
        "spin_seq": 0,
        "spin_ends_at": 0.0,
        "events": [],
        "seq": 0,
        "recess_start": None,  # when the fun-space countdown (recess / karaoke) began
        "fun": None,  # which fun space the puck landed on (only meaningful while phase == "fun")
        "act_seq": 0,  # bumped by every state-changing action (a new action restarts the turn timer)
        "idle_timeouts": 0,  # consecutive turns lost to the timer with no host/player action in between
        "timer_hold_until": 0.0,  # after a timeout, the next player's clock starts no earlier than this
        "timer_frozen": False,  # the host paused the timer (a sidebar): nothing times out until they resume
        "timer_frozen_left": None,  # seconds that were left when it was paused
        "today": {"date": "", "n": 0},  # puzzles finished on `date` (the computer's local date)
        "timer_start": None,  # server time the current turn timer started (None = no timer running)
        "message": i18n.t("signup_msg", "spanglish"),
        "msg": [["signup_msg", {}]],  # the message as (key, args) parts, so it can be re-rendered when the language changes
        "settings": default_settings(),
    }


class Game:
    def __init__(self, state: dict | None = None, rng: random.Random | None = None):
        self.s = fresh_state()
        if state:
            settings = {**default_settings(), **state.get("settings", {})}
            settings.pop("camera", None)  # old saves: the game no longer shows a camera
            settings.pop("language", None)  # old saves: the game is always Spanglish now
            self.s.update(state)
            self.s["settings"] = settings
            if "msg" not in state:
                self.s["msg"] = None  # older save: keep its rendered message text
            self._use_builtin_wheel()
            if self.s["phase"] == "idle" and not self.s["round"] and len(self.s["players"]) < SIGNUP_PLAYERS:
                self.s["phase"] = "signup"  # an old save that never got going
            self._park_if_no_players()  # a save that was left with a live puzzle and nobody playing
        self.rng = rng or random.Random()
        self.now = time.time
        self._undo: list[dict] = []
        self._timer_sig = None

    # ------------------------------------------------------------ internals
    def _snap(self, reset_idle: bool = True):
        self._undo.append(copy.deepcopy(self.s))
        del self._undo[:-50]
        self.s["act_seq"] += 1
        self.s["timer_hold_until"] = 0.0  # any real action starts the clock right away
        if reset_idle:
            self.s["idle_timeouts"] = 0

    def _event(self, type_: str, **data):
        self.s["seq"] += 1
        self.s["events"].append({"seq": self.s["seq"], "type": type_, **data})
        del self.s["events"][:-20]

    @property
    def lang(self) -> str:
        return "spanglish"  # always both languages

    def _rerender(self):
        if self.s["msg"]:
            self.s["message"] = i18n.render(self.s["msg"], self.lang)

    def _say(self, key: str, **kw):
        self.s["msg"] = [[key, kw]]
        self._rerender()

    def _say_more(self, key: str, **kw):
        if self.s["msg"] is not None:
            self.s["msg"].append([key, kw])
            self._rerender()

    @property
    def player(self) -> dict:
        return self.s["players"][self.s["turn"]]

    def _today(self) -> str:
        return datetime.fromtimestamp(self.now()).strftime("%Y-%m-%d")

    def _count_done(self):
        """A puzzle just finished (solved or revealed): add it to today's tally."""
        d = self.s["today"]
        if d.get("date") != self._today():
            d["date"], d["n"] = self._today(), 0
        d["n"] += 1

    def puzzles_today(self) -> int:
        d = self.s["today"]
        return d["n"] if d.get("date") == self._today() else 0

    def reset_puzzles_today(self):
        self.s["today"] = {"date": "", "n": 0}

    def new_game(self):
        """Start over: drop every player, zero the puzzle counter, back to the signup screen."""
        keep = {k: self.s[k] for k in ("settings", "wedges", "events", "seq", "spin_seq", "act_seq", "used")}
        self.s = {**fresh_state(), **keep}
        self.s["spin_ends_at"] = 0.0
        self._undo.clear()
        self._timer_sig = None
        self.s["act_seq"] += 1
        self._say("signup_msg")

    def _next_player(self):
        self.s["turn"] = (self.s["turn"] + 1) % len(self.s["players"])
        self.s["chain"] = False

    def _at_menu(self) -> bool:
        """The player is choosing what to do: the normal turn menu, or right after a correct consonant."""
        s = self.s
        return s["phase"] == "turn" or (s["phase"] == "consonant" and s["chain"])

    def _check_idx(self, index: int):
        if not 0 <= index < len(self.s["players"]):
            raise GameError("No such player")

    def _require_puzzle_live(self):
        if self.s["phase"] in ("signup", "idle", "round_over"):
            raise GameError("Start a puzzle first" if self.s["phase"] != "round_over" else "Round is over - start a new puzzle")

    def _require_not_spinning(self):
        if self.now() < self.s["spin_ends_at"]:
            raise GameError("The puck is still dropping")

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
        if self.s["phase"] == "signup":
            if len(self.s["players"]) >= SIGNUP_PLAYERS:
                self.s["phase"] = "idle"
                self._say("start")
            else:
                self._say("signup_left", n=SIGNUP_PLAYERS - len(self.s["players"]))

    def remove_player(self, index: int):
        self._check_idx(index)
        self._snap()
        del self.s["players"][index]
        if index < self.s["turn"]:
            self.s["turn"] -= 1
        if self.s["turn"] >= len(self.s["players"]):
            self.s["turn"] = 0
        self._park_if_no_players()

    def _park_if_no_players(self):
        """Nobody left to take a turn: stop the live puzzle (add a player and start a new one to carry on)."""
        s = self.s
        if not s["players"] and s["phase"] not in ("signup", "idle", "round_over"):
            s["phase"], s["fun"], s["free"], s["wedge"], s["turn"] = "idle", None, False, None, 0
            s["timer_start"] = None
            self._say("no_players")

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
        self.s["chain"] = False
        if self.s["phase"] in ("consonant", "vowel", "solving", "fun"):
            self.s["phase"] = "turn"
        self._say("turn_of", name=self.player["name"])

    def reset_scores(self):
        self._snap()
        for p in self.s["players"]:
            p["round"] = p["total"] = 0

    # -------------------------------------------------------------- puzzle
    def new_puzzle(self, puzzle: dict):
        if not self.s["players"]:
            raise GameError("Add at least one player first")
        phrase = normalize_phrase(puzzle["phrase"])
        grid = build_layout(phrase)
        if grid is None:
            raise GameError("That phrase does not fit on the board")
        self._snap()
        s = self.s
        s["round"] += 1
        s["puzzle"] = {
            "id": puzzle["id"],
            "category": puzzle.get("category", ""),
            "hint": puzzle.get("hint", ""),
            "lang": i18n.norm_puzzle_lang(puzzle.get("lang")),
            "phrase": phrase,
            "grid": grid,
        }
        s["used"] = []
        s["revealed_all"] = False
        s["hint_visible"] = False
        s["wedge"] = None
        s["free"] = False
        s["chain"] = False
        s["phase"] = "turn"
        for p in s["players"]:
            p["round"] = 0
        # Rotate from the previous starter, not from the round number: the player count changes as people
        # join or leave, and round-based maths then skips whoever joined last.
        n = len(s["players"])
        s["starter"] = 0 if s["round"] <= 1 else (s.get("starter", 0) + 1) % n
        s["turn"] = s["starter"]
        self._say("spin_prompt", name=self.player["name"])
        self._event("new_puzzle")

    def show_hint(self, visible: bool = True):
        self._snap()
        self.s["hint_visible"] = bool(visible)

    def reveal_all(self):
        self._require_puzzle_live()
        self._snap()
        self.s["revealed_all"] = True
        self.s["phase"] = "round_over"
        self._count_done()
        self._say("revealed")
        self._event("reveal_all")

    # --------------------------------------------------------------- turns
    def spin(self, index: int | None = None):
        self._require_puzzle_live()
        self._require_not_spinning()
        if not self._at_menu():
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
        duration = round(self.rng.uniform(4.5, 6.0), 2)
        s["spin"] = {
            "seq": s["spin_seq"],
            "index": index,
            "seed": self.rng.randrange(1, 2**31),
            "duration": duration,
        }
        s["spin_ends_at"] = self.now() + duration + 0.6
        s["wedge"] = index
        s["chain"] = False
        w = s["wedges"][index]
        name = self.player["name"]
        s["free"] = False
        if w["type"] == "cash":
            s["phase"] = "consonant"
            self._say("cash", name=name, label=w["label"])
        elif w["type"] == "free":
            s["phase"] = "consonant"
            s["free"] = True
            self._say("free", name=name)
            self._event("free_play")
        elif w["type"] in FUN_KINDS:
            s["phase"] = "fun"  # waits for the host: nothing else can happen until they continue
            s["fun"] = w["type"]
            s["recess_start"] = self.now() if w["type"] in FUN_SECONDS else None
            self._say("fun_" + w["type"], name=name)
            self._event("fun", kind=w["type"])
        elif w["type"] == "bankrupt":
            self.player["round"] = 0
            self._next_player()
            s["phase"] = "turn"
            self._say("bankrupt", name=name, next=self.player["name"])
            self._event("bankrupt")
        else:  # lose a turn
            self._next_player()
            s["phase"] = "turn"
            self._say("lose_turn", next=self.player["name"])
            self._event("lose_turn")

    def fun_done(self):
        """The host finished the fun space; the same player drops again."""
        if self.s["phase"] != "fun":
            raise GameError("No fun space is waiting")
        self._require_not_spinning()
        self._snap()
        self.s["phase"] = "turn"
        self.s["fun"] = None
        self._say("spin_prompt", name=self.player["name"])
        self._event("fun_done")

    def buy_vowel(self):
        self._require_puzzle_live()
        self._require_not_spinning()
        if not self._at_menu():
            raise GameError("Finish the current action first")
        if self.player["round"] < VOWEL_COST:
            raise GameError(f"Not enough points - a vowel costs {VOWEL_COST}")
        if not any(c in VOWELS for c in self._hidden_letters()):
            raise GameError("No vowels left in the puzzle")
        self._snap()
        self.s["chain"] = False
        self.s["phase"] = "vowel"
        self._say("buy_vowel", name=self.player["name"], cost=VOWEL_COST)

    def guess(self, letter: str):
        letter = normalize_phrase(letter or "")
        if not is_letter(letter):
            raise GameError("Enter a single letter A-Z (or Ñ)")
        self._require_puzzle_live()
        self._require_not_spinning()
        s = self.s
        phase = s["phase"]
        if phase not in ("consonant", "vowel"):
            raise GameError("Drop the puck or buy a vowel before guessing a letter")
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
                self._say("hit_earn", count=count, letter=letter, s="s" if count > 1 else "", name=name, gain=gain)
            else:
                self._say("hit_keep", count=count, letter=letter, s="s" if count > 1 else "", name=name)
            self._event("letter", letter=letter, count=count)
            hidden = self._hidden_letters()
            more = any(c not in VOWELS for c in hidden) or (s["free"] and bool(hidden))
            if phase == "consonant" and more:
                s["chain"] = True  # keep going: same wedge (or free play), call another letter
            else:
                s["phase"] = "turn"
                s["free"] = False
                s["chain"] = False
            if not hidden:
                self._say_more("board_full")
        else:
            self._event("miss", letter=letter)
            if phase == "consonant" and s["free"]:
                self._say("miss_free", letter=letter, name=name)
            else:
                self._next_player()
                self._say("miss", letter=letter, next=self.player["name"])
            s["phase"] = "turn"
            s["free"] = False

    def solve_start(self):
        self._require_puzzle_live()
        self._require_not_spinning()
        if not self._at_menu():
            raise GameError("Finish the current action first")
        self._snap()
        self.s["chain"] = False
        self.s["phase"] = "solving"
        self._say("solving", name=self.player["name"])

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
            self._count_done()
            self._say("solved", name=name, gained=gained)
            self._event("solve")
        else:
            self._event("miss", letter="")
            self._next_player()
            s["phase"] = "turn"
            self._say("wrong", name=name, next=self.player["name"])

    def cancel(self):
        if self.s["phase"] not in ("vowel", "solving"):
            raise GameError("Nothing to cancel")
        self._snap()
        self.s["phase"] = "turn"
        self._say("turn_of", name=self.player["name"])

    def pass_turn(self):
        self._require_puzzle_live()
        self._snap()
        self._next_player()
        self.s["phase"] = "turn"
        self.s["free"] = False
        self._say("turn_of", name=self.player["name"])

    def _use_builtin_wheel(self):
        """The board is fixed. A saved game from an older board gets the current one; if it was in the middle
        of a result on the old board, that result no longer means anything, so that player just drops again."""
        s = self.s
        builtin = parse_wedges(DEFAULT_WEDGE_TEXT)
        if s["wedges"] == builtin:
            return
        s["wedges"] = builtin
        s["wedge"] = None
        s["spin"] = None
        s["fun"] = None
        if s["phase"] in ("consonant", "fun"):
            s["phase"] = "turn"
            s["free"] = False
            if s["players"]:
                self._say("spin_prompt", name=self.player["name"])

    # ------------------------------------------------------------- misc
    def sfx(self, name: str):
        self._event("sfx", name=str(name))

    def set_settings(self, volume=None, muted=None, turn_timer=None):
        st = self.s["settings"]
        if turn_timer is not None:
            try:
                st["turn_timer"] = max(0, min(MAX_TURN_SECONDS, int(turn_timer)))
            except (TypeError, ValueError):
                raise GameError("Turn timer must be a number of seconds (0 turns it off)")
            if st["turn_timer"] == 0:
                self.s["timer_frozen"], self.s["timer_frozen_left"] = False, None
        if volume is not None:
            st["volume"] = max(0.0, min(1.0, float(volume)))
        if muted is not None:
            st["muted"] = bool(muted)

    def undo(self):
        if not self._undo:
            raise GameError("Nothing to undo")
        prev = self._undo.pop()
        keep = {k: self.s[k] for k in ("settings", "wedges", "events", "seq", "spin_seq", "spin", "spin_ends_at",
                                        "timer_frozen", "timer_frozen_left")}
        self.s = prev
        self.s.update(keep)
        self.s["spin_ends_at"] = 0.0
        self._timer_sig = None  # always give the restored player a fresh clock
        self._say("undo")

    # ------------------------------------------------------------ what the player can do
    def choices(self) -> dict:
        """What the current player may do right now, for the on-screen 'your options' panel.

        Each option has a state: 'ok' (available), 'no' (not available now) or 'info' (just a prompt).
        """
        s = self.s
        phase = s["phase"]

        lang = self.lang

        def info(i, label):
            return {"id": i, "label": label, "state": "info"}

        if phase == "signup":
            return {"who": None, "turn": None, "options": [info("wait", i18n.t("c_signup", lang))]}
        if phase == "idle":
            return {"who": None, "turn": None, "options": [info("wait", i18n.t("c_wait", lang))]}
        if phase == "round_over":
            return {"who": None, "turn": None, "options": [info("over", i18n.t("c_over", lang))]}
        p = self.player
        if phase == "turn":
            hidden = self._hidden_letters()
            can_spin = any(c not in VOWELS for c in hidden)
            can_vowel = p["round"] >= VOWEL_COST and any(c in VOWELS for c in hidden)

            def opt(i, label, ok):
                return {"id": i, "label": label if ok else label + " \u2715", "state": "ok" if ok else "no"}

            options = [opt("spin", i18n.t("c_spin", lang), can_spin),
                       opt("vowel", i18n.t("c_vowel", lang, cost=VOWEL_COST), can_vowel),
                       opt("solve", i18n.t("c_solve", lang), True)]
        elif phase == "consonant":
            if s["free"]:
                options = [info("consonant", i18n.t("c_free", lang))]
            else:
                wedge = s["wedges"][s["wedge"]]
                options = [info("consonant", i18n.t("c_again" if s["chain"] else "c_consonant", lang, label=wedge["label"]))]
            if s["chain"]:  # the player can also change what they do next
                hidden = self._hidden_letters()
                can_vowel = p["round"] >= VOWEL_COST and any(c in VOWELS for c in hidden)
                options.append({"id": "vowel", "label": i18n.t("c_vowel", lang, cost=VOWEL_COST) + ("" if can_vowel else " \u2715"),
                                "state": "ok" if can_vowel else "no"})
                options.append({"id": "solve", "label": i18n.t("c_solve", lang), "state": "ok"})
        elif phase == "vowel":
            options = [info("vowel", i18n.t("c_callvowel", lang, cost=VOWEL_COST))]
        elif phase == "fun":
            options = [info("fun", i18n.t("c_fun", lang))]
        else:  # solving
            options = [info("solve", i18n.t("c_solving", lang))]
        return {"who": p["name"], "turn": s["turn"], "options": options}

    # ------------------------------------------------------------ turn timer
    def sync_timer(self):
        """(Re)start the turn timer whenever a new action has put us in a waiting phase.

        Idempotent: it only does anything when the action counter, phase, player or timer length changed.
        The timer starts once the puck has landed.
        """
        s = self.s
        secs = s["settings"]["turn_timer"]
        sig = (s["act_seq"], s["phase"], s["turn"], secs)
        if sig == self._timer_sig:
            return
        self._timer_sig = sig
        if secs > 0 and s["phase"] in WAIT_PHASES and not self.timer_paused():
            s["timer_start"] = max(self.now(), s["spin_ends_at"], s["timer_hold_until"])
            if s["timer_frozen"]:
                s["timer_frozen_left"] = float(secs)  # a new turn begins while paused: frozen at full time
        else:
            s["timer_start"] = None

    def _idle_limit(self) -> int:
        return max(2, len(self.s["players"]))

    def timer_paused(self) -> bool:
        """True once a full round of turns has timed out with nobody acting: stop nagging until the host acts."""
        s = self.s
        return s["settings"]["turn_timer"] > 0 and s["phase"] in WAIT_PHASES and s["idle_timeouts"] >= self._idle_limit()

    def pause_timer(self):
        """Host sidebar: freeze the turn timer. New turns also start frozen, until the host resumes."""
        s = self.s
        secs = s["settings"]["turn_timer"]
        if secs <= 0:
            raise GameError("The turn timer is turned off")
        if s["timer_frozen"]:
            raise GameError("The timer is already paused")
        self.sync_timer()
        start = s["timer_start"]
        s["timer_frozen_left"] = float(min(secs, max(0.0, start + secs - self.now()))) if start is not None else float(secs)
        s["timer_frozen"] = True

    def resume_timer(self):
        """Carry on from exactly where the timer was paused."""
        s = self.s
        if not s["timer_frozen"]:
            raise GameError("The timer isn't paused")
        self.sync_timer()
        secs = s["settings"]["turn_timer"]
        left = s["timer_frozen_left"] if s["timer_frozen_left"] is not None else float(secs)
        s["timer_frozen"], s["timer_frozen_left"] = False, None
        if s["timer_start"] is not None:
            s["timer_start"] = max(self.now() + left - secs, s["spin_ends_at"], s["timer_hold_until"])

    def timed_out(self) -> bool:
        self.sync_timer()
        if self.s["timer_frozen"]:
            return False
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
            self._say("timeout_solo", name=name)
        else:
            self._say("timeout", name=name, next=self.player["name"])
        if self.timer_paused():
            self._say_more("timer_paused")
        s["timer_hold_until"] = self.now() + TIMEOUT_GRACE_SECONDS
        self._event("timeout")

    def _timer_view(self):
        start = self.s["timer_start"]
        if start is None:
            return None
        secs = self.s["settings"]["turn_timer"]
        if self.s["timer_frozen"]:
            left = self.s["timer_frozen_left"] if self.s["timer_frozen_left"] is not None else float(secs)
            return {"id": int(start * 1000), "seconds": secs, "left": round(left, 2), "paused": True}
        return {"id": int(start * 1000), "seconds": secs, "left": round(max(0.0, start + secs - self.now()), 2), "paused": False}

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
            "category": i18n.category_label(p["category"], self.lang) if p else "",
            "hint": p["hint"] if p and s["hint_visible"] else "",
            "puzzle_lang": p.get("lang", "en") if p else "en",
            "hint_tag": i18n.hint_tag(p.get("lang", "en"), self.lang) if p else "",
            "signup": self._signup_view() if s["phase"] == "signup" else None,
            "board": self._board(),
            "used": s["used"],
            "wedges": [{"label": i18n.wedge_label(w, self.lang), "type": w["type"]} for w in s["wedges"]],
            "wedge": s["wedge"],
            "spin": s["spin"],
            "events": s["events"],
            "message": s["message"],
            "settings": s["settings"],
            "timer": self._timer_view(),
            "free": s["free"],
            "chain": s["chain"],
            "choices": self.choices(),
            "fun": self._fun_view(),
            "timer_frozen": s["timer_frozen"],
            "puzzles_today": self.puzzles_today(),
        }

    def _signup_view(self):
        """The 'we need volunteers' card shown before the first game."""
        left = max(0, SIGNUP_PLAYERS - len(self.s["players"]))
        return {"need": SIGNUP_PLAYERS, "left": left,
                "title": i18n.t("su_title", self.lang), "what": i18n.t("su_what", self.lang),
                "how": i18n.t("su_how", self.lang), "count": i18n.t("su_count", self.lang, n=left)}

    def _fun_view(self):
        """The big on-screen card shown while a fun space is waiting for the host."""
        s = self.s
        if s["phase"] != "fun" or s["fun"] not in FUN_KINDS:
            return None
        kind, lang = s["fun"], self.lang
        countdown = None
        if kind in FUN_SECONDS and s.get("recess_start") is not None:
            total = FUN_SECONDS[kind]
            countdown = {"id": int(s["recess_start"] * 1000), "seconds": total,
                         "left": round(max(0.0, s["recess_start"] + total - self.now()), 2)}
        return {
            "countdown": countdown,
            "kind": kind,
            "icon": FUN_ICONS[kind],
            "who": i18n.t("card_landed", lang, name=self.player["name"].upper()),
            "title": i18n.t("card_" + kind, lang),
            "sub": i18n.t("card_" + kind + "_sub", lang),
        }

    def admin_state(self, puzzles: list[dict] | None = None) -> dict:
        d = self.public_state()
        p = self.s["puzzle"]
        d.update(
            phrase=p["phrase"] if p else "",
            full_hint=p["hint"] if p else "",
            puzzle_lang=p.get("lang", "en") if p else "en",
            letters=LETTERS,
            hint_visible=self.s["hint_visible"],
            free=self.s["free"],
            can_undo=bool(self._undo),
            timer_paused=self.timer_paused(),
            spin_left=max(0.0, self.s["spin_ends_at"] - self.now()),
            vowel_cost=VOWEL_COST,
            fun_note=FUN_HOST_NOTES.get(self.s["fun"], "") if self.s["phase"] == "fun" else "",
            puzzles=puzzles or [],
        )
        return d
