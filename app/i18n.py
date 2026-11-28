"""English / Spanish / Spanglish text for everything the game says on screen.

The game always shows "spanglish": English and Spanish together, English first, separated by a newline.
Templates use str.format; names and numbers are passed in as arguments and are never translated.
"""
from __future__ import annotations

import unicodedata

LANGS = ("en", "es", "spanglish")
PUZZLE_LANGS = ("en", "es")
SEP = "\n"

# key -> (English, Spanish)
TEXT = {
    "signup_msg": ("We need 3 volunteers to play!", "¡Necesitamos 3 voluntarios para jugar!"),
    "signup_left": ("{n} more volunteer(s) needed", "Faltan {n} voluntario(s)"),
    "c_signup": ("WAITING FOR VOLUNTEERS", "ESPERANDO VOLUNTARIOS"),
    "su_title": ("WHO WANTS TO PLAY?", "¿QUIÉN QUIERE JUGAR?"),
    "su_what": ("Drop the puck, call letters, solve the puzzle. Puzzles come in English and Spanish!",
                "Suelta la ficha, di letras y resuelve el acertijo. ¡Hay acertijos en inglés y en español!"),
    "su_how": ("Want to play? Say so in the chat!", "¿Quieres jugar? ¡Dilo en el chat!"),
    "su_count": ("{n} more needed", "Faltan {n}"),
    "start": ("Add players and start a puzzle", "Añade jugadores y empieza un acertijo"),
    "turn_of": ("{name}'s turn", "Turno de {name}"),
    "spin_prompt": ("{name}, drop the puck!", "¡{name}, suelta la ficha!"),
    "cash": ("{name}: {label} pts - pick a consonant", "{name}: {label} pts - elige una consonante"),
    "free": ("{name}: FREE PLAY - pick any letter!", "{name}: ¡JUEGO LIBRE - elige cualquier letra!"),
    "bankrupt": ("BANKRUPT! {name} loses everything. {next}'s turn",
                 "¡BANCARROTA! {name} lo pierde todo. Turno de {next}"),
    "lose_turn": ("Lose a turn! {next}'s turn", "¡Pierdes el turno! Turno de {next}"),
    "buy_vowel": ("{name} buys a vowel ({cost} pts)", "{name} compra una vocal ({cost} pts)"),
    "hit_earn": ("{count} {letter}{s}! {name} earns {gain} pts", "¡{count} {letter}! {name} gana {gain} pts"),
    "hit_keep": ("{count} {letter}{s}! {name} keeps the turn", "¡{count} {letter}! {name} sigue jugando"),
    "board_full": (" - the board is full, solve it!", " - ¡el tablero está lleno, resuélvelo!"),
    "miss_free": ("No {letter}. Free play - {name} keeps the turn", "No hay {letter}. Juego libre - {name} sigue jugando"),
    "miss": ("No {letter}. {next}'s turn", "No hay {letter}. Turno de {next}"),
    "solving": ("{name} is solving the puzzle...", "{name} está resolviendo el acertijo..."),
    "solved": ("{name} solved it! +{gained} pts", "¡{name} lo resolvió! +{gained} pts"),
    "wrong": ("Sorry {name}. {next}'s turn", "Lo siento, {name}. Turno de {next}"),
    "revealed": ("The puzzle is revealed", "Se reveló el acertijo"),
    "timeout_solo": ("Time's up, {name}! Still your turn", "¡Se acabó el tiempo, {name}! Sigues tú"),
    "timeout": ("Time's up! {name} loses the turn. {next}'s turn",
                "¡Se acabó el tiempo! {name} pierde el turno. Turno de {next}"),
    "timer_paused": (" (timer paused until the host acts)", " (temporizador en pausa hasta que el anfitrión actúe)"),
    "undo": ("Undid the last action", "Se deshizo la última acción"),
    "no_players": ("No players left - add a player to continue", "No quedan jugadores - agrega uno para continuar"),
    # fun spaces: the host does something, then continues the game by hand
    "fun_karaoke": ("{name} landed on KARAOKE! Time to sing!", "¡{name} cayó en KARAOKE! ¡A cantar!"),
    "fun_pinball": ("{name} landed on PINBALL! Time to play", "¡{name} cayó en PINBALL! ¡A jugar!"),
    "fun_recess": ("{name} landed on RECESS! Break time", "¡{name} cayó en RECREO! ¡Hora de descansar!"),
    "fun_truth": ("{name} landed on TRUTH! Here comes a true fact", "¡{name} cayó en VERDAD! Aquí va un dato real"),
    "card_landed": ("{name} LANDED ON", "{name} CAYÓ EN"),
    "card_karaoke": ("KARAOKE!", "¡KARAOKE!"),
    "card_karaoke_sub": ("The host sings for 30 seconds", "El anfitrión canta durante 30 segundos"),
    "card_pinball": ("PINBALL!", "¡PINBALL!"),
    "card_pinball_sub": ("The host plays 2 minutes of pinball", "El anfitrión juega 2 minutos de pinball"),
    "card_recess": ("RECESS!", "¡RECREO!"),
    "card_recess_sub": ("2-minute break - music time", "Descanso de 2 minutos - ¡a poner música!"),
    "card_truth": ("TRUTH!", "¡VERDAD!"),
    "card_truth_sub": ("A true fact about the host", "Un dato real sobre el anfitrión"),
    "c_fun": ("WAITING FOR THE HOST", "ESPERANDO AL ANFITRIÓN"),
    # the "your options" panel
    "c_wait": ("WAITING FOR A PUZZLE", "ESPERANDO UN ACERTIJO"),
    "c_over": ("ROUND OVER", "FIN DE LA RONDA"),
    "c_spin": ("DROP", "SOLTAR"),
    "c_vowel": ("BUY A VOWEL {cost}", "COMPRAR VOCAL {cost}"),
    "c_solve": ("SOLVE", "RESOLVER"),
    "c_again": ("CONSONANT {label} PTS", "CONSONANTE {label} PTS"),
    "c_free": ("ANY LETTER - FREE PLAY!", "¡CUALQUIER LETRA - JUEGO LIBRE!"),
    "c_consonant": ("CALL A CONSONANT - {label} PTS EACH", "DI UNA CONSONANTE - {label} PTS C/U"),
    "c_callvowel": ("CALL A VOWEL ({cost} PTS)", "DI UNA VOCAL ({cost} PTS)"),
    "c_solving": ("SOLVE THE PUZZLE!", "¡RESUELVE EL ACERTIJO!"),
    # plinko slots
    "w_bankrupt": ("BANKRUPT", "BANCARROTA"),
    "w_lose": ("LOSE A TURN", "PIERDE TURNO"),
    "w_free": ("FREE PLAY", "JUEGO LIBRE"),
    "w_karaoke": ("KARAOKE", "KARAOKE"),
    "w_pinball": ("PINBALL", "PINBALL"),
    "w_recess": ("RECESS", "RECREO"),
    "w_truth": ("TRUTH", "VERDAD"),
    # hint line: which language the puzzle is in (shown in Spanglish mode)
    "tag_en": ("ENGLISH PUZZLE", "ACERTIJO EN INGLÉS"),
    "tag_es": ("SPANISH PUZZLE", "ACERTIJO EN ESPAÑOL"),
}

# puzzle categories we can translate; anything else is shown as typed
CATEGORIES = [
    ("Phrase", "Frase"), ("Food & Drink", "Comida y bebida"), ("Place", "Lugar"), ("Landmark", "Monumento"),
    ("Title", "Título"), ("Event", "Evento"), ("Around the House", "En casa"), ("Occupation", "Ocupación"),
    ("Fun & Games", "Juegos y diversión"), ("Song", "Canción"), ("Thing", "Cosa"),
]
_CAT = {}
for _en, _es in CATEGORIES:
    _CAT[_en.casefold()] = (_en, _es)
    _CAT[_es.casefold()] = (_en, _es)


def norm_puzzle_lang(value) -> str:
    """'en' / 'es' from loose input like 'Spanish', 'español', 'ES'. Raises ValueError otherwise."""
    v = unicodedata.normalize("NFD", str(value or "en").strip().lower())[:2]
    if v in PUZZLE_LANGS:
        return v
    raise ValueError(f"Unknown puzzle language '{value}' (use en or es)")


def _combine(en: str, es: str, lang: str) -> str:
    if lang == "es":
        return es
    if lang == "spanglish":
        return en if en == es else en + SEP + es
    return en


def t(key: str, lang: str, **kw) -> str:
    en, es = TEXT[key]
    return _combine(en.format(**kw), es.format(**kw), lang)


def render(parts, lang: str) -> str:
    """parts = [(key, kwargs), ...]: concatenate per language first, then combine (so Spanglish stays two lines)."""
    en = "".join(TEXT[k][0].format(**kw) for k, kw in parts)
    es = "".join(TEXT[k][1].format(**kw) for k, kw in parts)
    return _combine(en, es, lang)


def wedge_label(wedge: dict, lang: str) -> str:
    key = {"bankrupt": "w_bankrupt", "lose": "w_lose", "free": "w_free", "karaoke": "w_karaoke",
           "pinball": "w_pinball", "recess": "w_recess", "truth": "w_truth"}.get(wedge["type"])
    return t(key, lang) if key else wedge["label"]


def category_label(category: str, lang: str) -> str:
    pair = _CAT.get((category or "").strip().casefold())
    if not pair:
        return category or ""
    return _combine(pair[0], pair[1], lang)


def hint_tag(puzzle_lang: str, lang: str) -> str:
    """'ENGLISH PUZZLE / ACERTIJO EN INGLÉS'."""
    return t("tag_es" if puzzle_lang == "es" else "tag_en", lang)
