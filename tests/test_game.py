import random

import pytest
from fastapi.testclient import TestClient

from app.game import VOWEL_COST, Game, GameError, build_layout, parse_wedges
from app.main import create_app
from app.store import SEED_PUZZLES, Store

WEDGES = "500, 1000, BANKRUPT, LOSE, FREE"  # indexes 0..4


def make_game(phrase="HELLO WORLD", players=("Ann", "Bob", "Cy")):
    g = Game(rng=random.Random(1))
    clock = [1000.0]
    g.now = lambda: clock[0]
    g.clock = clock
    g.set_wedges(WEDGES)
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
    assert g.s["phase"] == "turn"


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
    with pytest.raises(GameError, match="spinning"):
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
        assert first["phase"] == "idle"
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
    assert len(rejected) == 1 and rejected[0]["args"] == {"letter": "A"} and "Spin" in rejected[0]["error"]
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
