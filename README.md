# Wheel of Fortune for video calls

A Wheel of Fortune game you run on a video call. You control it from a web page; the game board,
spinning wheel, scores and your camera appear in the call as a **virtual webcam** (via OBS).

```
 Admin page (you) ──► Python server ──► Display page ──► OBS Browser Source ──► OBS Virtual Camera ──► Zoom / Meet / Teams
 /admin               game rules         /display (1280x720)                       (pick it as your camera)
```

## 1. Install (Windows)

1. Install **Python 3.10+** (python.org) and then `pip install pipenv`.
2. Install **OBS Studio** (obsproject.com), version 28 or newer (Virtual Camera is built in).
3. Double-click **`run.bat`** (first run installs dependencies). It opens the host page at
   <http://localhost:8000/admin>. Leave the window open.

macOS/Linux: `./run.sh`.

## 2. Send the game into your video call (OBS)

1. In OBS: **Sources → + → Browser**. URL: `http://localhost:8000/display`, Width **1280**, Height **720**.
   Tick **Control audio via OBS** (so you can route the sound effects).
2. **Settings → Video**: set Base and Output resolution to **1280x720**.
3. Click **Start Virtual Camera**.
4. In Zoom/Meet/Teams choose camera **"OBS Virtual Camera"**.

### Your own camera on screen
Pick one:
- **In OBS (most reliable):** add **Sources → + → Video Capture Device** (your webcam) *above* the browser
  source, and resize/position it over the camera box at the top right (the box starts at x=900,y=20, 360x203).
  In the admin page, un-tick *Show my camera on screen* so the game doesn't also try to open the webcam.
- **In the game page:** tick *Show my camera on screen* in the admin page, click *Detect cameras*, pick yours.
  The display page opens the webcam itself. (Only one app can use a webcam at a time, so don't also add it in OBS.)

### Sound effects in the call
The virtual camera carries **video only**. To let people hear the wheel/dings, either:
- In the call app use **Share screen → share computer sound**, or
- Install a virtual audio cable (e.g. **VB-Cable**), set OBS **Settings → Audio → Advanced → Monitoring Device**
  to *CABLE Input*, set the browser source to *Monitor and Output*, and choose *CABLE Output* as your
  microphone in the call (use a mixer such as Voicemeeter if you also want your voice on it).

If you open `/display` in a normal browser to test, click the page once to enable audio.

## 3. Running a game

1. **Players**: add everyone on the admin page.
2. **Puzzles**: paste a list into the Puzzle list box, one per line: `Category | PHRASE | optional hint`
   (a few samples are pre-loaded). Phrases must fit the 12/14/14/12 board. You can also import/export files.
3. Press **Next puzzle** (or *Play* on a specific one). The first player is up.
4. When a player says what they want to do:
   - **Spin** → the wheel spins on the display and lands on a wedge → click the letter they call
     (or just press the key). Consonants pay the wedge value × count.
   - **Buy vowel** ($250) → click the vowel.
   - **Solve** → then **Correct** / **Incorrect** (you judge the spelling).
5. Bankrupt, Lose a Turn and Free Play wedges are handled automatically. **Undo** reverses the last step,
   and every score is editable if you need to fix something.

The game state is saved to `data/` so a restart keeps your players and puzzles.

## Notes
- The server listens on `127.0.0.1` only. To use your phone as the remote, run `run.bat --host 0.0.0.0`
  and open `http://<your-pc-ip>:8000/admin`. There is no password, so only do this on a network you trust.
- Sounds are synthesized in the browser (no audio files), in the spirit of the show but not copies of it.
- Tests: `pipenv run pytest`.
