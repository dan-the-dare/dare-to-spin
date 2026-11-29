import copy
import random

import pytest
from fastapi.testclient import TestClient

from app.game import DEFAULT_TURN_SECONDS as DT
from app.game import TIMEOUT_GRACE_SECONDS as GRACE
from app.game import VOWEL_COST, Game, GameError, build_layout, normalize_phrase, parse_wedges
from app.main import create_app
from app.store import SEED_PUZZLES, Store

WEDGES = "500, 1000, BANKRUPT, LOSE, FREE"  # indexes 0..4


def set_wheel(g, text):
    """Give a game a known wheel (the host can't change the real one)."""
    g.s["wedges"] = parse_wedges(text)
    g.s["wedge"] = None
    g.s["spin"] = None


def make_game(phrase="HELLO WORLD", players=("Ann", "Bob", "Cy")):
    g = Game(rng=random.Random(1))
    clock = [1000.0]
    g.now = lambda: clock[0]
    g.clock = clock
    set_wheel(g, WEDGES)
    for p in players:
        g.add_player(p)
    g.new_puzzle({"id": "x", "category": "Phrase", "phrase": phrase})
    return g


def spin(g, index):
    g.spin(index)
    g.clock[0] += 20  # let the wheel finish


def test_layout_fits_and_centers():
    grid = build_layout("BREAK THE ICE")
    assert [len(r) for r in grid] == [12, 14, 14, 12]
    assert " ".join(c or "_" for c in grid[1]).replace(" ", "").replace("_", " ").strip() == "BREAK THE ICE"
    assert build_layout("SUPERCALIFRAGILISTICEXPIALIDOCIOUS") is None


def test_seed_puzzles_all_fit():
    for line in SEED_PUZZLES.splitlines():
        assert build_layout(line.split("|")[1].strip()) is not None, line


def test_parse_wedges():
    w = parse_wedges("$500, bankrupt, lose a turn, free play, 900")
    assert [x["type"] for x in w] == ["cash", "bankrupt", "lose", "free", "cash"]
    with pytest.raises(GameError):
        parse_wedges("500, banana, 600, 700")
    with pytest.raises(GameError):
        parse_wedges("BANKRUPT, LOSE, FREE, BANKRUPT")


def test_consonant_scores_per_letter_and_keeps_turn():
    g = make_game()
    spin(g, 1)  # $1000
    g.guess("L")  # 3 L's
    assert g.player["name"] == "Ann" and g.player["round"] == 3000
    assert g.s["phase"] == "consonant" and g.s["chain"]  # may keep calling consonants without spinning


def test_wrong_consonant_passes_turn():
    g = make_game()
    spin(g, 0)
    g.guess("Z")
    assert g.player["name"] == "Bob"
    assert g.s["players"][0]["round"] == 0


def test_cannot_guess_before_spinning_or_repeat_letters():
    g = make_game()
    with pytest.raises(GameError):
        g.guess("L")
    spin(g, 0)
    g.guess("L")
    spin(g, 0)
    with pytest.raises(GameError, match="already"):
        g.guess("L")
    with pytest.raises(GameError, match="consonant"):
        g.guess("E")


def test_cannot_act_while_wheel_spinning():
    g = make_game()
    g.spin(0)
    with pytest.raises(GameError, match="dropping"):
        g.guess("L")


def test_bankrupt_and_lose_a_turn():
    g = make_game()
    g.players = g.s["players"]
    g.s["players"][0]["round"] = 700
    spin(g, 2)  # BANKRUPT
    assert g.s["players"][0]["round"] == 0 and g.player["name"] == "Bob"
    spin(g, 3)  # LOSE A TURN
    assert g.player["name"] == "Cy"


def test_vowel_costs_money_and_needs_funds():
    g = make_game()
    with pytest.raises(GameError, match="Not enough"):
        g.buy_vowel()
    spin(g, 1)
    g.guess("L")  # 3000
    g.buy_vowel()
    with pytest.raises(GameError, match="Pick a vowel"):
        g.guess("W")
    g.guess("O")
    assert g.player["round"] == 3000 - VOWEL_COST
    assert g.player["name"] == "Ann" and g.s["phase"] == "turn"


def test_wrong_vowel_still_costs_and_passes_turn():
    g = make_game()
    g.s["players"][0]["round"] = 500
    g.buy_vowel()
    g.guess("U")
    assert g.s["players"][0]["round"] == 250
    assert g.player["name"] == "Bob"


def test_free_play_allows_vowel_without_cost_and_keeps_turn_on_miss():
    g = make_game()
    spin(g, 4)
    g.guess("E")
    assert g.s["players"][0]["round"] == 0 and g.player["name"] == "Ann"
    spin(g, 4)
    g.guess("Z")
    assert g.player["name"] == "Ann"


def test_solve_correct_banks_round_score():
    g = make_game()
    spin(g, 0)
    g.guess("H")
    g.solve_start()
    g.solve_result(True)
    assert g.s["players"][0]["total"] == 500
    assert g.s["phase"] == "round_over"
    assert all(c["s"] != "hidden" for row in g.public_state()["board"] for c in row)


def test_solve_wrong_passes_turn():
    g = make_game()
    g.solve_start()
    g.solve_result(False)
    assert g.player["name"] == "Bob" and g.s["phase"] == "turn"


def test_next_puzzle_rotates_starting_player_and_resets_round():
    g = make_game()
    g.s["players"][0]["round"] = 900
    g.new_puzzle({"id": "y", "category": "", "phrase": "TEST"})
    assert g.player["name"] == "Bob"
    assert g.s["players"][0]["round"] == 0 and g.s["used"] == []


def test_public_state_hides_phrase():
    g = make_game()
    pub = g.public_state()
    assert "HELLO" not in str(pub)
    assert "phrase" in g.admin_state()


def test_undo_restores_state_but_keeps_settings():
    g = make_game()
    spin(g, 1)
    g.guess("L")
    g.set_settings(volume=0.2)
    g.undo()
    assert g.s["used"] == [] and g.s["phase"] == "consonant"
    assert g.s["settings"]["volume"] == 0.2


def test_remove_player_keeps_turn_valid():
    g = make_game()
    g.set_turn(2)
    g.remove_player(0)
    assert g.player["name"] == "Cy"


# ---------------------------------------------------------------- API
@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path))


def post(client, **body):
    return client.post("/api/action", json=body)


def test_api_flow_and_websocket_push(client):
    with client.websocket_connect("/ws?role=display") as ws:
        first = ws.receive_json()
        assert first["phase"] == "signup"
        assert post(client, type="add_player", name="Ann").status_code == 200
        assert ws.receive_json()["players"][0]["name"] == "Ann"
        assert post(client, type="new_puzzle").status_code == 200
        state = ws.receive_json()
        assert state["phase"] == "turn" and "phrase" not in state
    admin = client.get("/api/state").json()
    assert admin["phrase"] and any(p["used"] for p in admin["puzzles"])


def test_api_errors_are_400(client):
    r = post(client, type="guess", letter="A")
    assert r.status_code == 400 and "error" in r.json()
    assert post(client, type="nope").status_code == 400
    assert post(client, type="add_player", bogus=1).status_code == 400


def test_bulk_add_validates_lines(client):
    r = client.post("/api/puzzles/bulk", json={"text": "Phrase | LOOK BEFORE YOU LEAP | hint\nbad line\nThing | " + "X" * 30}).json()
    assert r["added"] == 1 and len(r["errors"]) == 2


def test_state_survives_restart(tmp_path):
    c1 = TestClient(create_app(tmp_path))
    post(c1, type="add_player", name="Zed")
    c2 = TestClient(create_app(tmp_path))
    assert c2.get("/api/state").json()["players"][0]["name"] == "Zed"


def test_store_pick_order_and_exhaustion(tmp_path):
    s = Store(tmp_path)
    n = len(s.puzzles)
    for _ in range(n):
        s.mark_used(s.pick()["id"])
    with pytest.raises(ValueError):
        s.pick()


# ---------------------------------------------------------------- logging
def read_log(tmp_path):
    import json as _json
    return [_json.loads(line) for line in (tmp_path / "logs" / "game.log").read_text(encoding="utf-8").splitlines()]


def test_actions_and_rejections_are_logged_with_state(tmp_path):
    c = TestClient(create_app(tmp_path))
    post(c, type="add_player", name="Ann")
    post(c, type="new_puzzle")
    post(c, type="guess", letter="A")  # rejected: must spin first
    post(c, type="spin", index=0)
    recs = read_log(tmp_path)
    assert recs[0]["event"] == "startup"
    actions = [r for r in recs if r["event"] == "action"]
    assert [a["type"] for a in actions] == ["add_player", "new_puzzle", "spin"]
    rejected = [r for r in recs if r["event"] == "action_rejected"]
    assert len(rejected) == 1 and rejected[0]["args"] == {"letter": "A"} and "Drop the puck" in rejected[0]["error"]
    spin_rec = actions[-1]
    assert spin_rec["state"]["phase"] == "consonant" and spin_rec["state"]["spin"]["index"] == 0
    assert spin_rec["state"]["puzzle"]["phrase"] and spin_rec["ts"].endswith("+00:00")


def test_websocket_connections_and_puzzle_changes_are_logged(tmp_path):
    c = TestClient(create_app(tmp_path))
    with c.websocket_connect("/ws?role=admin"):
        pass
    c.post("/api/puzzles/bulk", json={"text": "Phrase | LOOK BEFORE YOU LEAP"})
    events = [r["event"] for r in read_log(tmp_path)]
    assert "client_connected" in events and "client_disconnected" in events and "puzzles_bulk_add" in events


def test_unexpected_error_is_logged_and_returns_500(tmp_path):
    app = create_app(tmp_path)
    c = TestClient(app, raise_server_exceptions=False)
    app.state.game.add_player = lambda **kw: 1 / 0
    r = post(c, type="add_player", name="x")
    assert r.status_code == 500
    rec = [x for x in read_log(tmp_path) if x["event"] == "action_error"][0]
    assert "ZeroDivisionError" in rec["traceback"]


def test_log_endpoint_and_logging_failure_is_harmless(tmp_path, monkeypatch):
    c = TestClient(create_app(tmp_path))
    post(c, type="add_player", name="Ann")
    text = c.get("/api/log?lines=10").text
    assert '"event": "action"' in text
    import app.gamelog as gl
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(gl, "json", type("J", (), {"dumps": staticmethod(boom)}))  # only the logger's json
    assert post(c, type="add_player", name="Bob").status_code == 200


# ---------------------------------------------------------------- turn timer
def timer(g):
    return g.public_state()["timer"]


def test_timer_defaults_to_10_seconds_and_counts_down():
    g = make_game()
    assert g.s["settings"]["turn_timer"] == DT
    assert timer(g) == {"id": timer(g)["id"], "seconds": DT, "left": float(DT), "paused": False}
    g.clock[0] += 4
    assert timer(g)["left"] == DT - 4
    g.clock[0] += 60
    assert timer(g)["left"] == 0.0  # expired, but still reported so the display can show TIME!


def test_timer_not_running_when_idle_solving_or_round_over():
    g = Game(rng=random.Random(1))
    assert timer(g) is None
    g = make_game()
    g.solve_start()
    assert timer(g) is None
    g.solve_result(True)
    assert g.s["phase"] == "round_over" and timer(g) is None


def test_timer_restarts_on_each_new_action_and_player():
    g = make_game()
    g.clock[0] += 7
    g.solve_start()
    g.solve_result(False)  # Bob's turn
    assert timer(g)["left"] == float(DT)
    g.clock[0] += 5
    g.pass_turn()
    assert timer(g)["left"] == float(DT)


def test_timer_waits_for_the_wheel_to_stop():
    g = make_game()
    g.spin(0)
    ends = g.s["spin_ends_at"]
    assert timer(g)["left"] > DT  # still spinning: full time plus the remaining spin
    g.clock[0] = ends + 3
    assert timer(g)["left"] == DT - 3
    g.guess("L")  # correct letter: Ann keeps the turn and gets a fresh timer
    assert timer(g)["left"] == float(DT)


def test_timer_can_be_disabled_and_is_validated():
    g = make_game()
    g.set_settings(turn_timer=0)
    assert timer(g) is None
    g.set_settings(turn_timer=25)
    g.pass_turn()
    assert timer(g)["seconds"] == 25
    g.set_settings(turn_timer=-5)
    assert g.s["settings"]["turn_timer"] == 0
    g.set_settings(turn_timer=99999)
    assert g.s["settings"]["turn_timer"] == 300
    with pytest.raises(GameError):
        g.set_settings(turn_timer="soon")


def test_timer_restarts_after_undo_and_after_server_restart(tmp_path):
    g = make_game()
    g.pass_turn()
    g.clock[0] += 8
    g.undo()
    assert timer(g)["left"] == float(DT)
    c1 = TestClient(create_app(tmp_path))
    post(c1, type="add_player", name="Zed")
    post(c1, type="new_puzzle")
    c2 = TestClient(create_app(tmp_path))  # resumed game gets a fresh timer rather than an expired one
    assert c2.get("/api/state").json()["timer"]["left"] > 9


def test_timer_in_api_state_and_setting_via_action(client):
    post(client, type="add_player", name="Ann")
    assert client.get("/api/state").json()["timer"] is None
    post(client, type="new_puzzle")
    assert client.get("/api/state").json()["timer"]["seconds"] == DT
    assert post(client, type="set_settings", turn_timer=30).status_code == 200
    assert client.get("/api/state").json()["timer"]["seconds"] == 30
    assert post(client, type="set_settings", turn_timer="x").status_code == 400


# ---------------------------------------------------------------- timeout -> auto pass
def expire(g, extra=0.1):
    g.sync_timer()
    g.clock[0] = g.s["timer_start"] + g.s["settings"]["turn_timer"] + extra


def test_timed_out_only_after_deadline_and_only_while_waiting():
    g = make_game()
    assert not g.timed_out()
    g.clock[0] += DT - 0.1
    assert not g.timed_out()
    g.clock[0] += 0.2
    assert g.timed_out()
    g.set_settings(turn_timer=0)
    assert not g.timed_out()
    g.set_settings(turn_timer=10)
    g.solve_start()  # solving: nobody is on the clock
    g.clock[0] += 999
    assert not g.timed_out()


def test_timeout_passes_the_turn_without_touching_money():
    g = make_game()
    spin(g, 1)  # Ann lands on $1000 and must call a consonant
    g.s["players"][0]["round"] = 700
    expire(g)
    assert g.timed_out()
    g.timeout()
    assert g.player["name"] == "Bob" and g.s["phase"] == "turn" and not g.s["free"]
    assert g.s["players"][0]["round"] == 700
    assert "Time's up" in g.s["message"] and g.s["events"][-1]["type"] == "timeout"
    assert timer(g)["left"] == float(DT + GRACE)  # Bob's clock starts after the grace period
    with pytest.raises(GameError):
        g.solve_start(); g.timeout()  # not allowed while solving


def test_timeout_during_vowel_purchase_costs_nothing():
    g = make_game()
    g.s["players"][0]["round"] = 500
    g.buy_vowel()
    expire(g)
    g.timeout()
    assert g.s["players"][0]["round"] == 500 and g.player["name"] == "Bob"


def test_single_player_timeout_keeps_the_turn():
    g = make_game(players=("Solo",))
    expire(g)
    g.timeout()
    assert g.player["name"] == "Solo" and "Still your turn" in g.s["message"]


def test_timer_pauses_after_a_full_round_of_timeouts_and_resumes_on_action():
    g = make_game()  # 3 players -> pauses after 3 in a row
    for i in range(3):
        assert timer(g) is not None
        expire(g)
        g.timeout()
    assert timer(g) is None and g.timer_paused()
    assert "paused" in g.s["message"]
    g.clock[0] += 999
    assert not g.timed_out()  # no more nagging
    g.pass_turn()  # any real action wakes it up
    assert not g.timer_paused() and timer(g)["left"] == float(DT) and g.s["idle_timeouts"] == 0


def test_a_real_action_between_timeouts_resets_the_streak():
    g = make_game()
    expire(g); g.timeout()
    expire(g); g.timeout()
    g.pass_turn()
    expire(g); g.timeout()
    assert not g.timer_paused() and g.s["idle_timeouts"] == 1


def test_undo_reverses_a_timeout():
    g = make_game()
    expire(g)
    g.timeout()
    g.undo()
    assert g.player["name"] == "Ann" and g.s["idle_timeouts"] == 0
    assert timer(g)["left"] == float(DT)


def test_server_timer_tick_ends_turn_and_logs_it(tmp_path):
    import asyncio
    app = create_app(tmp_path)
    game = app.state.game
    clock = [5000.0]
    game.now = lambda: clock[0]
    c = TestClient(app)
    for n in ("Ann", "Bob"):
        post(c, type="add_player", name=n)
    post(c, type="new_puzzle")
    assert asyncio.run(app.state.timer_tick()) is False
    clock[0] += DT + 0.5
    assert asyncio.run(app.state.timer_tick()) is True
    state = c.get("/api/state").json()
    assert state["turn"] == 1 and state["events"][-1]["type"] == "timeout"
    assert asyncio.run(app.state.timer_tick()) is False  # Bob has a fresh clock
    assert any(r["event"] == "timeout" for r in read_log(tmp_path))


# ---------------------------------------------------------------- on-screen options
def opts(g):
    c = g.public_state()["choices"]
    return c["who"], {o["id"]: o["state"] for o in c["options"]}, [o["label"] for o in c["options"]]


def test_options_idle_and_round_over():
    g = Game(rng=random.Random(1))
    assert opts(g)[0] is None and opts(g)[1] == {"wait": "info"}
    g = make_game()
    g.solve_start(); g.solve_result(True)
    assert opts(g)[1] == {"over": "info"}


def test_options_at_start_of_turn_show_what_is_available():
    g = make_game()
    who, states, labels = opts(g)
    assert who == "Ann"
    assert states == {"spin": "ok", "vowel": "no", "solve": "ok"}  # no money yet: vowel is crossed out
    assert labels[1].startswith("BUY A VOWEL 250") and labels[1].endswith("✕")
    g.s["players"][0]["round"] = 250
    assert opts(g)[1]["vowel"] == "ok"


def test_options_hide_spin_when_only_vowels_remain():
    g = make_game(phrase="AI")
    g.s["players"][0]["round"] = 500
    assert opts(g)[1] == {"spin": "no", "vowel": "ok", "solve": "ok"}
    g = make_game(phrase="MY")  # no vowels at all: vowel can't be bought even with money
    g.s["players"][0]["round"] = 500
    assert opts(g)[1]["vowel"] == "no" and opts(g)[1]["spin"] == "ok"


def test_options_for_consonant_vowel_free_play_and_solving():
    g = make_game()
    spin(g, 1)
    who, states, labels = opts(g)
    assert states == {"consonant": "info"} and labels == ["CALL A CONSONANT - 1000 PTS EACH\nDI UNA CONSONANTE - 1000 PTS C/U"]
    assert g.public_state()["free"] is False
    g.guess("L")
    g.buy_vowel()
    assert opts(g)[2] == [f"CALL A VOWEL ({VOWEL_COST} PTS)\nDI UNA VOCAL ({VOWEL_COST} PTS)"]
    g.guess("O")
    g.solve_start()
    assert opts(g)[2] == ["SOLVE THE PUZZLE!\n¡RESUELVE EL ACERTIJO!"]
    g.cancel()
    spin(g, 4)  # FREE PLAY
    assert opts(g)[2] == ["ANY LETTER - FREE PLAY!\n¡CUALQUIER LETRA - JUEGO LIBRE!"] and g.public_state()["free"] is True


# ------------------------------------------------------------ languages
def test_always_spanglish_with_no_language_setting():
    g = make_game()
    assert "language" not in g.s["settings"]
    with pytest.raises(TypeError):
        g.set_settings(language="es")
    st = g.public_state()
    assert st["message"] == "Ann, drop the puck!\n¡Ann, suelta la ficha!"
    assert st["choices"]["options"][0]["label"].split("\n") == ["DROP", "SOLTAR"]
    assert next(w for w in st["wedges"] if w["type"] == "bankrupt")["label"] == "LOSE IT ALL\nPIERDES TODO"
    spin(g, 0)
    g.guess("L")
    assert g.s["message"] == "3 Ls! Ann earns 1500 pts\n¡3 L! Ann gana 1500 pts"
    spin(g, 0)
    g.guess("Z")  # miss
    assert g.s["message"] == "No Z. Bob's turn\nNo hay Z. Turno de Bob"


def test_suffix_parts_stay_in_one_language_per_line():
    g = make_game(phrase="BC", players=("Ann",))
    spin(g, 0)
    g.guess("B")
    spin(g, 0)
    g.guess("C")
    assert g.s["message"].endswith(" - the board is full, solve it!\n¡1 C! Ann gana 500 pts - ¡el tablero está lleno, resuélvelo!")


def test_hint_tag_always_names_the_puzzle_language():
    g = make_game()
    g.new_puzzle({"id": "e", "category": "Frase", "phrase": "PAN COMIDO", "hint": "Algo fácil", "lang": "es"})
    st = g.public_state()
    assert st["hint_tag"] == "SPANISH PUZZLE\nACERTIJO EN ESPAÑOL" and st["hint"] == ""  # the tag shows before the hint does
    g.show_hint()
    assert g.public_state()["hint"] == "Algo fácil"
    assert g.public_state()["category"] == "Phrase\nFrase"
    g.new_puzzle({"id": "f", "category": "Phrase", "phrase": "BREAK THE ICE"})
    assert g.public_state()["hint_tag"] == "ENGLISH PUZZLE\nACERTIJO EN INGLÉS"


def test_signup_waits_for_three_volunteers():
    g = Game(rng=random.Random(1))
    st = g.public_state()
    assert st["phase"] == "signup" and st["signup"]["left"] == 3 and "\n" in st["signup"]["how"]
    assert "WAITING FOR VOLUNTEERS" in st["choices"]["options"][0]["label"]
    with pytest.raises(GameError):
        g.reveal_all()
    g.add_player("Ann")
    assert g.public_state()["signup"]["left"] == 2 and "2 more" in g.s["message"]
    g.add_player("Bob")
    g.add_player("Cy")
    st = g.public_state()
    assert st["phase"] == "idle" and st["signup"] is None
    g.add_player("Di")
    assert g.s["phase"] == "idle"


def test_signup_can_be_skipped_by_starting_with_fewer_players():
    g = Game(rng=random.Random(1))
    g.add_player("Ann")
    g.new_puzzle({"id": "x", "category": "Phrase", "phrase": "HI"})
    assert g.s["phase"] == "turn" and g.public_state()["signup"] is None


def test_old_save_without_msg_keeps_its_message():
    g = Game({"message": "old text", "settings": {"language": "es"}})
    assert g.public_state()["message"] == "old text"
    assert "language" not in g.s["settings"]


def test_puzzle_picking_uses_both_languages(tmp_path):
    st = Store(tmp_path)
    langs = set()
    while True:
        try:
            p = st.pick()
        except ValueError:
            break
        langs.add(p["lang"])
        st.mark_used(p["id"])
    assert langs == {"en", "es"}


def test_spanish_letters_accents_and_enye():
    assert normalize_phrase("¿Más vale tarde que nunca?") == "MAS VALE TARDE QUE NUNCA?"
    assert normalize_phrase("cumpleaños") == "CUMPLEAÑOS"
    g = make_game(phrase="Cien años de soledad", players=("Ann",))
    assert g.s["puzzle"]["phrase"] == "CIEN AÑOS DE SOLEDAD"
    spin(g, 0)
    g.guess("ñ")
    assert "Ñ" in g.s["used"] and g.player["round"] == 500
    spin(g, 0)
    g.guess("n")
    assert "N" in g.s["used"]


def test_bulk_add_language_column(tmp_path):
    st = Store(tmp_path)
    st.puzzles = []
    added, errors = st.bulk_add("Frase | PAN COMIDO | Fácil | es\nPhrase | BREAK THE ICE\nFrase | EL REY LEÓN | | ES\nX | HI | | klingon")
    assert added == 3 and len(errors) == 1 and "klingon" in errors[0]
    assert [p["lang"] for p in st.puzzles] == ["es", "en", "es"]
    assert st.puzzles[2]["phrase"] == "EL REY LEON"
    st.puzzles = []
    st.bulk_add("Frase | PAN COMIDO", default_lang="es")
    assert st.puzzles[0]["lang"] == "es"


def test_spanish_puzzles_over_the_api(tmp_path):
    client = TestClient(create_app(tmp_path))
    client.post("/api/action", json={"type": "add_player", "name": "Ana"})
    es_id = next(p["id"] for p in client.get("/api/state").json()["puzzles"] if p["lang"] == "es")
    assert client.post("/api/action", json={"type": "new_puzzle", "id": es_id}).status_code == 200
    assert client.get("/api/state").json()["puzzle_lang"] == "es"
    assert "| es" in client.get("/api/puzzles/export").json()["text"]


def test_old_saves_with_camera_settings_still_load(tmp_path):
    import json as _json
    (tmp_path / "game.json").write_text(_json.dumps({"settings": {"volume": 0.3, "camera": {"enabled": True, "device_id": "x", "mirror": True}}}))
    st = TestClient(create_app(tmp_path)).get("/api/state").json()
    assert st["settings"]["volume"] == 0.3 and "camera" not in st["settings"]


def test_next_clock_starts_after_a_grace_period_following_a_timeout():
    assert GRACE == 2
    g = make_game()
    expire(g)
    g.timeout()
    assert timer(g)["left"] == DT + GRACE
    g.clock[0] += GRACE - 0.1
    assert timer(g)["left"] == pytest.approx(DT + 0.1) and not g.timed_out()
    g.clock[0] += 0.1
    assert timer(g)["left"] == pytest.approx(DT)  # now the real countdown begins
    g.clock[0] += DT + 0.1
    assert g.timed_out()


def test_acting_during_the_grace_period_starts_the_clock_immediately():
    g = make_game()
    expire(g)
    g.timeout()
    g.pass_turn()  # the host steps in right away
    assert timer(g)["left"] == float(DT)


def test_undo_of_timeout_clears_the_grace_period():
    g = make_game()
    expire(g)
    g.timeout()
    g.undo()
    assert timer(g)["left"] == float(DT)


def test_tech_tiktok_pack_imports_cleanly(tmp_path):
    import pathlib as _pl
    text = (_pl.Path(__file__).resolve().parent.parent / "puzzle_packs" / "tech-tiktok.txt").read_text(encoding="utf-8")
    s = Store(tmp_path)
    before = len(s.puzzles)
    added, errors = s.bulk_add(text)
    assert errors == [] and added == 50
    phrases = [p["phrase"] for p in s.puzzles[before:]]
    assert len(set(phrases)) == 50


# ---------------------------------------------------------------- fun spaces
FUN_WHEEL = "500, KARAOKE, 600, RECESS, TRUTH, 1000"  # indexes 0..5


def fun_game(**kw):
    g = make_game(**kw)
    set_wheel(g, FUN_WHEEL)
    return g


def test_parse_fun_wedges_and_aliases():
    w = parse_wedges("500, KARAOKE, 600, Recess, truth, 600")
    assert [x["type"] for x in w] == ["cash", "karaoke", "cash", "recess", "truth", "cash"]
    assert [x["type"] for x in parse_wedges("500, recreo, verdad, karaoke, 700")][1:4] == ["recess", "truth", "karaoke"]
    assert parse_wedges("500, pinball, 600, 700")[1]["value"] == 750  # retired space -> points


def test_default_wheel_has_the_three_fun_spaces_spread_out():
    from app.game import DEFAULT_WEDGE_TEXT
    w = parse_wedges(DEFAULT_WEDGE_TEXT)
    assert len(w) == 16
    fun = [i for i, x in enumerate(w) if x["type"] in ("karaoke", "recess", "truth")]
    assert sorted(w[i]["type"] for i in fun) == ["karaoke", "recess", "truth"]
    assert all(b - a >= 2 for a, b in zip(fun, fun[1:]))


def test_landing_on_a_fun_space_waits_for_the_host():
    g = fun_game()
    spin(g, 1)  # KARAOKE
    assert g.s["phase"] == "fun" and g.player["name"] == "Ann"
    pub = g.public_state()
    assert pub["fun"]["kind"] == "karaoke" and "ANN" in pub["fun"]["who"] and pub["fun"]["countdown"]["seconds"] == 90
    assert g.s["events"][-1] == {**g.s["events"][-1], "type": "fun", "kind": "karaoke"}
    assert "KARAOKE" in g.s["message"]
    # nothing else can happen while it waits
    for call in (lambda: g.spin(0), lambda: g.buy_vowel(), lambda: g.solve_start(), lambda: g.guess("L")):
        with pytest.raises(GameError):
            call()
    g.clock[0] += 9999
    assert timer(g) is None and not g.timed_out()  # no turn timer: the host is on the clock, not the player


def test_each_fun_space_has_its_own_card():
    g = fun_game()
    seen = {}
    for idx in (1, 3, 4):
        g.s["phase"] = "turn"
        spin(g, idx)
        seen[g.public_state()["fun"]["kind"]] = g.public_state()["fun"]["title"]
    assert seen == {"karaoke": "KARAOKE!\n¡KARAOKE!", "recess": "RECESS!\n¡RECREO!",
                    "truth": "TRUTH!\n¡VERDAD!"}
    assert g.admin_state()["fun_note"] == "The player tells a true fact about themselves."


def test_host_must_continue_and_the_same_player_spins_again():
    g = fun_game()
    spin(g, 3)  # RECESS
    g.fun_done()
    assert g.s["phase"] == "turn" and g.player["name"] == "Ann"  # keeps the turn
    assert g.public_state()["fun"] is None
    assert g.s["events"][-1]["type"] == "fun_done" and "drop the puck" in g.s["message"]
    assert timer(g)["left"] == float(DT)  # a fresh clock for the spin
    with pytest.raises(GameError, match="No fun space"):
        g.fun_done()


def test_cannot_continue_while_the_wheel_is_still_spinning():
    g = fun_game()
    g.spin(1)
    with pytest.raises(GameError, match="dropping"):
        g.fun_done()
    g.clock[0] += 20
    g.fun_done()


def test_undo_around_fun_spaces():
    g = fun_game()
    spin(g, 1)
    g.fun_done()
    g.undo()
    assert g.s["phase"] == "fun" and g.public_state()["fun"]["kind"] == "karaoke"
    g.undo()
    assert g.s["phase"] == "turn" and g.public_state()["fun"] is None


def test_fun_space_options_panel_and_both_languages():
    g = fun_game()
    spin(g, 3)  # RECESS
    c = g.public_state()["choices"]
    assert c["who"] == "Ann" and c["options"][0]["state"] == "info" and "WAITING FOR THE HOST" in c["options"][0]["label"]
    pub = g.public_state()
    assert pub["fun"]["title"] == "RECESS!\n¡RECREO!" and "CAYÓ EN" in pub["fun"]["who"]
    assert [w["label"] for w in pub["wedges"]][1:5] == ["KARAOKE", "600", "RECESS\nRECREO", "TRUTH\nVERDAD"]


def test_set_turn_cancels_a_waiting_fun_space():
    g = fun_game()
    spin(g, 4)
    g.set_turn(1)
    assert g.s["phase"] == "turn" and g.player["name"] == "Bob" and g.public_state()["fun"] is None


def test_fun_done_over_the_api(client):
    post(client, type="add_player", name="Ann")
    post(client, type="new_puzzle")
    assert post(client, type="fun_done").status_code == 400  # nothing waiting


def test_the_wheel_is_fixed_and_cannot_be_edited():
    from app.game import DEFAULT_WEDGE_TEXT
    assert [w["type"] for w in Game().s["wedges"]] == [w["type"] for w in parse_wedges(DEFAULT_WEDGE_TEXT)]
    assert not hasattr(Game, "set_wedges")


def test_wheel_editing_is_gone_from_the_api_and_admin_state(client):
    assert post(client, type="set_wedges", text="500, 600, 700, 800").status_code == 400
    state = client.get("/api/state").json()
    assert "wedge_text" not in state and "default_wedge_text" not in state
    assert len(state["wedges"]) == 16


def test_saved_games_with_an_old_wheel_get_the_current_one(tmp_path):
    import json as _json
    old = [{"type": "cash", "label": str(v), "value": v} for v in (100, 200, 300, 400, 500)]
    (tmp_path / "game.json").write_text(_json.dumps({
        "wedges": old, "wedge": 2, "phase": "consonant", "turn": 0, "round": 1,
        "players": [{"name": "Zed", "round": 0, "total": 0}],
        "puzzle": {"id": "x", "category": "", "hint": "", "phrase": "HELLO", "grid": build_layout("HELLO")},
    }))
    c = TestClient(create_app(tmp_path))
    st = c.get("/api/state").json()
    assert len(st["wedges"]) == 16 and st["wedge"] is None
    assert st["phase"] == "turn" and "drop the puck" in st["message"]  # Zed just spins again
    assert post(c, type="spin").status_code == 200


def test_saved_game_on_the_current_wheel_is_left_alone(tmp_path):
    c1 = TestClient(create_app(tmp_path))
    for n in ("Ann", "Bob"):
        post(c1, type="add_player", name=n)
    post(c1, type="new_puzzle")
    post(c1, type="spin", index=0)
    c2 = TestClient(create_app(tmp_path))  # restart in the middle of a spin result
    st = c2.get("/api/state").json()
    assert st["wedge"] == 0 and st["phase"] == "consonant"


# ---------------------------------------------------------------- pause / resume the timer
def test_pause_freezes_the_clock_and_resume_continues_from_the_same_point():
    g = make_game()
    g.sync_timer()  # the server does this right after every action
    g.clock[0] += 5
    g.pause_timer()
    assert timer(g)["paused"] is True and timer(g)["left"] == DT - 5
    g.clock[0] += 500  # a long sidebar
    assert timer(g)["left"] == DT - 5 and not g.timed_out()
    g.resume_timer()
    assert timer(g)["paused"] is False and timer(g)["left"] == DT - 5
    g.clock[0] += 5
    assert timer(g)["left"] == DT - 10
    g.clock[0] += DT
    assert g.timed_out()


def test_nobody_times_out_while_paused_and_a_new_turn_starts_frozen():
    g = make_game()
    g.pause_timer()
    g.pass_turn()  # the game carries on during the sidebar: Bob is up, on a frozen full clock
    assert g.player["name"] == "Bob" and timer(g)["paused"] is True and timer(g)["left"] == DT
    g.clock[0] += 999
    assert not g.timed_out() and timer(g)["left"] == DT
    g.resume_timer()
    g.clock[0] += 3
    assert timer(g)["left"] == DT - 3


def test_pause_resume_validation():
    g = make_game()
    with pytest.raises(GameError, match="isn't paused"):
        g.resume_timer()
    g.pause_timer()
    with pytest.raises(GameError, match="already paused"):
        g.pause_timer()
    g.resume_timer()
    g.set_settings(turn_timer=0)
    with pytest.raises(GameError, match="turned off"):
        g.pause_timer()


def test_undo_does_not_change_a_pause_and_turning_the_timer_off_clears_it():
    g = make_game()
    g.pass_turn()
    g.pause_timer()
    g.undo()  # reverses the pass, but the host's pause stays
    assert g.player["name"] == "Ann" and timer(g)["paused"] is True
    g.set_settings(turn_timer=0)
    g.set_settings(turn_timer=DT)
    assert g.s["timer_frozen"] is False and timer(g)["paused"] is False


def test_pausing_while_the_wheel_spins_does_not_lose_or_gain_time():
    g = make_game()
    g.spin(0)
    g.pause_timer()
    assert timer(g)["left"] == DT  # frozen at the full time, not the full time plus the spin
    g.clock[0] += 30  # spin ends during the sidebar
    g.resume_timer()
    assert timer(g)["left"] == pytest.approx(DT)


def test_pause_over_the_api_and_timer_survives_in_state(client):
    post(client, type="add_player", name="Ann")
    post(client, type="new_puzzle")
    assert post(client, type="resume_timer").status_code == 400
    assert post(client, type="pause_timer").status_code == 200
    st = client.get("/api/state").json()
    assert st["timer_frozen"] is True and st["timer"]["paused"] is True
    assert post(client, type="resume_timer").status_code == 200
    assert client.get("/api/state").json()["timer"]["paused"] is False


def test_server_tick_never_times_out_a_paused_timer(tmp_path):
    import asyncio
    app = create_app(tmp_path)
    game = app.state.game
    clock = [9000.0]
    game.now = lambda: clock[0]
    c = TestClient(app)
    for n in ("Ann", "Bob"):
        post(c, type="add_player", name=n)
    post(c, type="new_puzzle")
    post(c, type="pause_timer")
    clock[0] += 9999
    assert asyncio.run(app.state.timer_tick()) is False
    post(c, type="resume_timer")
    clock[0] += DT + 1
    assert asyncio.run(app.state.timer_tick()) is True


# ---------------------------------------------------------------- puzzles done today
def test_puzzles_done_today_counts_solved_and_revealed_puzzles():
    import datetime as _dt
    g = make_game()
    g.clock[0] = _dt.datetime(2026, 11, 27, 12, 0).timestamp()
    assert g.public_state()["puzzles_today"] == 0
    g.solve_start(); g.solve_result(False)   # a wrong answer is not a finished puzzle
    assert g.public_state()["puzzles_today"] == 0
    g.solve_start(); g.solve_result(True)
    assert g.public_state()["puzzles_today"] == 1
    g.new_puzzle({"id": "y", "category": "", "phrase": "TEST"})
    g.reveal_all()
    assert g.public_state()["puzzles_today"] == 2
    g.new_puzzle({"id": "z", "category": "", "phrase": "MORE"})  # started but not finished: not counted
    assert g.public_state()["puzzles_today"] == 2


def test_puzzles_today_resets_the_next_day_and_undo_takes_one_back():
    import datetime as _dt
    g = make_game()
    g.clock[0] = _dt.datetime(2026, 11, 27, 23, 50).timestamp()
    g.solve_start(); g.solve_result(True)
    assert g.public_state()["puzzles_today"] == 1
    g.clock[0] = _dt.datetime(2026, 11, 28, 0, 10).timestamp()  # after midnight
    assert g.public_state()["puzzles_today"] == 0
    g.new_puzzle({"id": "y", "category": "", "phrase": "TEST"})
    g.solve_start(); g.solve_result(True)
    assert g.public_state()["puzzles_today"] == 1
    g.undo()
    assert g.public_state()["puzzles_today"] == 0


def test_puzzles_today_survives_a_restart(tmp_path):
    c1 = TestClient(create_app(tmp_path))
    post(c1, type="add_player", name="Ann")
    post(c1, type="new_puzzle")
    post(c1, type="reveal_all")
    assert c1.get("/api/state").json()["puzzles_today"] == 1
    assert TestClient(create_app(tmp_path)).get("/api/state").json()["puzzles_today"] == 1


def test_static_files_are_always_revalidated(client):
    assert client.get("/static/display.js").headers["cache-control"] == "no-cache"


def test_new_puzzle_makes_every_letter_available_again():
    g = make_game()
    spin(g, 0)
    g.guess("L")
    spin(g, 0)
    g.guess("Z")
    assert g.public_state()["used"] == ["L", "Z"]
    g.solve_start(); g.solve_result(True)
    assert g.public_state()["used"] == ["L", "Z"]  # still shown struck out until the next puzzle
    g.new_puzzle({"id": "n", "category": "", "phrase": "NEW ONE"})
    assert g.s["used"] == [] and g.public_state()["used"] == []
    spin(g, 0)
    g.guess("L")  # a letter used in the last puzzle can be called again
    assert g.public_state()["used"] == ["L"]


def test_replaying_the_same_puzzle_starts_a_fresh_round_with_a_hidden_board():
    g = make_game()
    puzzle = {"id": "same", "category": "Phrase", "phrase": "HELLO WORLD"}
    g.new_puzzle(puzzle)
    r1 = g.public_state()["round"]
    spin(g, 0); g.guess("L")
    g.reveal_all()
    assert all(c["s"] != "hidden" for row in g.public_state()["board"] for c in row)
    g.new_puzzle(puzzle)
    pub = g.public_state()
    assert pub["round"] == r1 + 1 and pub["puzzle_id"] == "same"  # the display keys off round, not just the id
    assert pub["used"] == [] and all(c["c"] == "" for row in pub["board"] for c in row)


# ---------------------------------------------------------------- removing every player mid-puzzle
def _remove_everyone(g):
    while g.s["players"]:
        g.remove_player(0)


@pytest.mark.parametrize("setup", ["turn", "consonant", "vowel", "solving", "fun"])
def test_removing_all_players_mid_puzzle_does_not_crash(setup):
    g = make_game()
    if setup == "fun":
        set_wheel(g, "KARAOKE, KARAOKE, KARAOKE, 500")
        spin(g, 0)
    elif setup == "consonant":
        spin(g, 0)
    elif setup == "vowel":
        g.player["round"] = 1000
        g.buy_vowel()
    elif setup == "solving":
        g.solve_start()
    _remove_everyone(g)
    assert g.s["phase"] == "idle" and g.s["fun"] is None
    g.public_state(); g.admin_state()  # used to raise IndexError: list index out of range
    assert not g.timed_out()
    for action in (g.spin, g.pass_turn, g.solve_start, g.buy_vowel, g.reveal_all):
        with pytest.raises(GameError):
            action()
    with pytest.raises(GameError, match="Add at least one player"):
        g.new_puzzle({"id": "q", "category": "", "phrase": "HELLO"})
    g.add_player("Zed")  # and the game carries on with a fresh puzzle
    g.new_puzzle({"id": "q", "category": "", "phrase": "HELLO"})
    assert g.s["phase"] == "turn" and g.player["name"] == "Zed"


def test_a_saved_game_with_a_live_puzzle_and_no_players_loads_cleanly():
    g = make_game()
    state = copy.deepcopy(g.s)
    state["players"], state["turn"] = [], 0  # what an old/crashed save could look like
    g2 = Game(state)
    assert g2.s["phase"] == "idle"
    g2.public_state(); g2.admin_state()


# ---------------------------------------------------------------- keep guessing after a correct consonant
def test_correct_consonant_lets_the_player_keep_guessing_at_the_same_value():
    g = make_game()  # HELLO WORLD
    spin(g, 1)  # $1000
    g.guess("L")  # 3 L's = $3000
    assert g.player["name"] == "Ann" and g.s["phase"] == "consonant"
    g.guess("W")  # 1 W at the same $1000, no new spin
    assert g.player["round"] == 4000 and g.s["phase"] == "consonant" and g.player["name"] == "Ann"
    assert g.public_state()["choices"]["options"][0]["label"] == "CONSONANT 1000 PTS\nCONSONANTE 1000 PTS"


def test_a_wrong_consonant_ends_the_streak_and_passes_the_turn():
    g = make_game()
    spin(g, 1)
    g.guess("L")
    g.guess("Z")  # not in the puzzle
    assert g.player["name"] == "Bob" and g.s["phase"] == "turn" and not g.s["chain"]


def test_after_a_correct_consonant_the_player_can_still_spin_buy_a_vowel_or_solve():
    g = make_game()
    spin(g, 1); g.guess("L")
    g.buy_vowel()  # $3000 banked, still Ann's turn
    assert g.s["phase"] == "vowel" and not g.s["chain"]
    g.guess("E")
    assert g.s["phase"] == "turn"  # after a vowel it is the normal menu again
    g2 = make_game()
    spin(g2, 1); g2.guess("L")
    g2.solve_start()
    assert g2.s["phase"] == "solving"
    g3 = make_game()
    spin(g3, 1); g3.guess("L")
    spin(g3, 0)  # spinning again is still allowed
    assert g3.s["phase"] == "consonant" and not g3.s["chain"]


def test_vowels_are_still_refused_while_calling_another_consonant():
    g = make_game()
    spin(g, 1); g.guess("L")
    with pytest.raises(GameError, match="consonant"):
        g.guess("E")


def test_streak_ends_when_no_consonants_are_left():
    g = make_game(phrase="AB")
    spin(g, 1)
    g.guess("B")  # the only consonant
    assert g.s["phase"] == "turn" and not g.s["chain"]


def test_free_play_keeps_going_after_a_hit_and_any_letter_works():
    g = make_game()
    set_wheel(g, "FREE PLAY, FREE PLAY, FREE PLAY, 500")
    spin(g, 0)
    g.guess("E")  # a vowel is fine in free play, and costs nothing
    assert g.s["phase"] == "consonant" and g.s["free"] and g.player["name"] == "Ann"
    g.guess("Z")  # a miss in free play keeps the turn
    assert g.player["name"] == "Ann"


def test_streak_state_resets_on_timeout_pass_and_new_puzzle():
    g = make_game()
    spin(g, 1); g.guess("L")
    g.pass_turn()
    assert not g.s["chain"] and g.s["phase"] == "turn"
    g = make_game()
    spin(g, 1); g.guess("L")
    g.sync_timer(); expire(g); g.timeout()
    assert not g.s["chain"] and g.s["phase"] == "turn" and g.player["name"] == "Bob"
    g = make_game()
    spin(g, 1); g.guess("L")
    g.new_puzzle({"id": "n", "category": "", "phrase": "NEW ONE"})
    assert not g.s["chain"] and g.s["phase"] == "turn"


def test_undo_goes_back_out_of_a_streak():
    g = make_game()
    spin(g, 1); g.guess("L")
    g.undo()
    assert g.s["phase"] == "consonant" and not g.s["chain"] and g.player["round"] == 0


def test_starting_player_rotates_through_everyone_even_when_players_join_late(tmp_path=None):
    g = Game()
    for n in "ABC":
        g.add_player(n)
    starts = []
    for i in range(3):
        g.new_puzzle({"id": f"p{i}", "phrase": "HELLO WORLD"})
        starts.append(g.s["turn"])
    g.add_player("D")
    for i in range(4):
        g.new_puzzle({"id": f"q{i}", "phrase": "HELLO WORLD"})
        starts.append(g.s["turn"])
    assert starts == [0, 1, 2, 3, 0, 1, 2]


def test_reset_puzzles_today_zeroes_the_counter(tmp_path):
    c = TestClient(create_app(tmp_path))
    post(c, type="add_player", name="Ann")
    post(c, type="new_puzzle")
    post(c, type="reveal_all")
    assert c.get("/api/state").json()["puzzles_today"] == 1
    post(c, type="reset_puzzles_today")
    assert c.get("/api/state").json()["puzzles_today"] == 0
