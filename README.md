# Dare to Spell

A plinko-and-puzzle game you run on a live stream. You control it from a web page; the board, plinko
board and scores appear in a single game panel that you layer **over your camera inside TikTok LIVE Studio**,
in a vertical (9:16) stream made for phone viewing. The game itself never touches your camera.

```
 Admin page (you) ──► Python server ──► Game panel window ──► TikTok LIVE Studio: Window Capture
 /admin               game rules         /display (720x768)     layered over your camera ──► your stream
```

## 1. Install (Windows)

1. Install **64-bit Python 3.11+** (python.org) and then `pip install pipenv`.
2. Install **TikTok LIVE Studio** and log in.
3. Double-click **`run.bat`** (first run installs dependencies). It opens the host page at
   <http://localhost:8000/admin>. Leave the window open.

macOS/Linux: `./run.sh`.

## 2. Set up the stream (TikTok LIVE Studio)

1. In TikTok LIVE Studio, choose a **portrait** layout and add your **camera** as a source (it can fill the
   whole canvas; LIVE Studio's own camera source is the sharpest option).
2. Double-click **`display.bat`**. The game panel opens in its own window. Click once inside it to enable
   sound. Edit the size in `display.bat` if it doesn't fit your screen; keep it roughly 15:16, and bigger is sharper.
3. In LIVE Studio add a source: **Add source → Window Capture**, and select the *Dare to Spell* window. Place it
   over the **top** of the canvas, full width (crop off the title bar if it shows). It is the same width as a
   portrait canvas and about 60% as tall, so it covers the top 60% and leaves the bottom 40% for your face (or,
   with co-hosts, a 2x2 grid of squares for you and 3 guests).
4. Make sure your **microphone** is on in the audio mixer so viewers hear you.
5. Go live.

Keep the display window uncovered and not minimized, since some capture modes need it visible.
The exact menu names vary between LIVE Studio versions.

### Sound effects on the stream
The plinko clicks, dings and buzzers play from your computer's speakers. To put them on the stream, enable
your **system / desktop audio** in LIVE Studio's audio mixer (names vary by version). If your viewers hear them
twice or echo, use headphones.

## 3. Running a game

1. **Players**: add everyone on the admin page (up to 6 fit on the panel).
2. **Puzzles**: paste a list into the Puzzle list box, one per line: `Category | PHRASE | optional hint`
   (a few samples are pre-loaded). A ready-made pack of 50 easy tech + TikTok puzzles is in
   `puzzle_packs/tech-tiktok.txt`: add it with *Import file* in the Puzzle list. Phrases must fit the 12/14/14/12 board. You can also import/export files.
   Add a 4th column `en` or `es` to say which language a puzzle is in (default English, or whatever the
   *Language of lines with no en/es* box says): `Frase | PAN COMIDO | Algo muy fácil | es`. Accents are dropped
   (Á → A) and `¿ ¡` are ignored, but **Ñ** is its own letter.
3. Press **Next puzzle** (or *Play* on a specific one). The first player is up.
4. When a player says what they want to do:
   - **Drop puck** → a puck falls through the plinko board on the display and lands in a slot → click the letter they call
     (or just press the key). Consonants pay the slot's points × count.
     After a correct consonant the player keeps the turn and can call **more consonants at the same value**
     without dropping again (or drop, buy a vowel or solve instead). A wrong letter passes the turn.
   - **Buy vowel** (250 points) → click the vowel.
   - **Solve** → then **Correct** / **Incorrect** (you judge the spelling).
5. Bankrupt, Lose a Turn and Free Play slots are handled automatically. The board also has four **fun spaces**:
   **KARAOKE** (you sing for 30 seconds), **PINBALL** (you play 2 minutes of pinball), **RECESS** (2-minute break,
   you play music) and **TRUTH** (you tell a true fact about yourself). When one comes up, a big card covers the
   board, the game waits, and the player keeps their turn. Nothing happens until you click **Done - continue
   the game** on the admin page, and then the same player drops again.
   **Undo** reverses the last step,
   and every score is editable if you need to fix something.

**On-screen help for players:** the display always shows the A-Z letters (vowels in orange, called letters as
empty dashed slots, letters you can call right now glowing green, others greyed out) and a panel with the current player's options: DROP, BUY A
VOWEL (250) and SOLVE, with unavailable ones crossed out (for example a vowel when they can't afford one). After
a drop it says what to call next, such as "CALL A CONSONANT - 900 PTS EACH".

**Languages:** the game is always **Spanglish**: every on-screen text appears twice (English on top, Spanish
below): messages, the player's options, plinko slots, the category and the sound prompt. Under
the category it always says whether the puzzle is an **ENGLISH PUZZLE / ACERTIJO EN INGLÉS** or a **SPANISH PUZZLE /
ACERTIJO EN ESPAÑOL**. *Next/Random puzzle* picks from both languages. The host controls stay in English. Player
names, puzzle text and hints are shown exactly as typed; the category is translated when it's one of the built-in
names (Phrase/Frase, Title/Título, …).

**Volunteers:** a new game starts on a "WHO WANTS TO PLAY? / ¿QUIÉN QUIERE JUGAR?" card that says what the game is,
how to join (in English and Spanish) and how many more volunteers are needed. Add each volunteer on the admin
page; after the 3rd the card goes away. You can also start a puzzle early with fewer players.

**Turn timer:** while the host is waiting on a player (to choose spin / vowel / solve, or to call a letter),
a countdown bar runs on the display (default **20 seconds**, starts when the puck lands). When it hits zero
the display plays one soft two-note chime and the turn **passes automatically** to the next player, whose clock
starts 2 seconds later (no money is
lost, and a pending vowel purchase isn't charged). *Undo* reverses an automatic pass. If a whole round of turns
passes with nobody acting, the timer pauses so a host who stepped away isn't nagged; any action resumes it.
Change the length (0 = off) under *Sound & timer* in the admin page.
For a sidebar, press **⏸ Pause timer** in the Turn card (it becomes **▶ Resume timer**). The countdown freezes
on the display (grey bar with ⏸), nobody times out, and any turns that start meanwhile stay frozen at full time.
Resuming continues from exactly where it stopped. The display's top-right corner shows how many puzzles have been
finished today (solved or revealed; it resets at midnight, and Undo takes one back).

**Is the robot working?** Pick *Test robot (taps a tile)* in the sound test menu and press *Play on display*: the
robot walks on, pokes a tile and leaves, without changing the game. Keep the display window uncovered (a covered
window can stop animations; the game now keeps going anyway, but the picture won't update).

**The robot:** a small, clumsy robot walks on and taps each correct letter to reveal it (in whatever order it
feels like). It sometimes taps the wrong tile first, trips, or drops a bolt. About 1 appearance in 10 it wears a
sash (cycling "collect daily heart me!", "follow plz!", "tap tap tap!", "share the live!") and hangs around for a couple of seconds. It only appears when letters are revealed, and
a solve just flips the board without it. To preview: add `?sash=1` (always sash) or `?sash=0` (never) to the
display URL.

The game state is saved to `data/` so a restart keeps your players and puzzles.

## Notes
- The server listens on `127.0.0.1` only. To use your phone as the remote, run `run.bat --host 0.0.0.0`
  and open `http://<your-pc-ip>:8000/admin`. There is no password, so only do this on a network you trust.
- Sounds are synthesized in the browser (no audio files).
- **Game log** (for debugging): every action, rejected action, error, puzzle-list change and client connection is
  written as one JSON line to `data/logs/game.log` (UTC timestamps, rotates at 2 MB, keeps 5 old files), each with a
  snapshot of the game state. View the latest lines via the *game log* link in the admin page.
- Tests: `pipenv run pytest`.
