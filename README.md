# Dare to Spin

A wheel-and-puzzle game you run on a video call. You control it from a web page; the board, spinning wheel
and scores are drawn **over your camera** as a **vertical (9:16) virtual webcam** for phone-style video,
via OBS. All game graphics sit in the top half of the frame, so your face stays visible below.

```
 Admin page (you) ──► Python server ──► Display page ──► OBS Browser Source ──► OBS Virtual Camera ──► call app
 /admin               game rules         /display (720x1280)                      (pick it as your camera)
```

## 1. Install (Windows)

1. Install **64-bit Python 3.11+** (python.org) and then `pip install pipenv`.
2. Install **OBS Studio** (obsproject.com), version 28 or newer (Virtual Camera is built in).
3. Double-click **`run.bat`** (first run installs dependencies). It opens the host page at
   <http://localhost:8000/admin>. Leave the window open.

macOS/Linux: `./run.sh`.

## 2. Send the game into your video call (OBS)

First set the canvas to vertical: **Settings → Video**: Base and Output resolution **720x1280**.

Then pick ONE way to get your camera behind the graphics:

### Option A - the game page uses your camera (simplest)
1. In OBS: **Sources → + → Browser**. URL: `http://localhost:8000/display`, Width **720**, Height **1280**.
   Tick **Control audio via OBS**.
2. In the admin page, tick *Use my camera as the background*, click *Detect cameras*, and pick your webcam.
   (The page opens the webcam itself. Only one app can use a webcam at a time, so don't also add it in OBS.)

### Option B - OBS provides the camera (most reliable, lets you crop/position)
1. In OBS add **Sources → + → Video Capture Device** (your webcam). Right-click → Transform → *Fit to screen*
   (crop the sides so it fills the portrait frame).
2. Add **Sources → + → Browser** *above* it. URL: `http://localhost:8000/display?transparent=1`,
   Width **720**, Height **1280**. Tick **Control audio via OBS**.
3. In the admin page, un-tick *Use my camera as the background*.

Finally click **Start Virtual Camera** in OBS, and in Zoom/Meet/Teams choose camera **"OBS Virtual Camera"**.
(Most call apps send portrait video fine on phones; on desktop apps the portrait frame may show with side bars.)

### Sound effects in the call
The virtual camera carries **video only**. To let people hear the wheel/dings, either:
- In the call app use **Share screen → share computer sound**, or
- Install a virtual audio cable (e.g. **VB-Cable**), set OBS **Settings → Audio → Advanced → Monitoring Device**
  to *CABLE Input*, set the browser source to *Monitor and Output*, and choose *CABLE Output* as your
  microphone in the call (use a mixer such as Voicemeeter if you also want your voice on it).

If you open `/display` in a normal browser to test, click the page once to enable audio.

## 3. Running a game

1. **Players**: add everyone on the admin page (up to 6 fit in the top half).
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
- Sounds are synthesized in the browser (no audio files).
- Tests: `pipenv run pytest`.
