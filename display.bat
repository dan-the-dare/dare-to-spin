@echo off
rem Opens the Dare to Spell game panel in its own app window, ready for "Window Capture" in
rem TikTok LIVE Studio. The panel is 720x768 (a bit taller than wide).
rem   --window-size=WIDTH,HEIGHT : keep the content roughly 15:16 (720:768) and add ~40px of height
rem   for the title bar. Bigger is sharper, as long as it fits on your screen.
set URL=http://localhost:8000/display
start "" msedge --app=%URL% --window-size=810,904 --window-position=20,20
