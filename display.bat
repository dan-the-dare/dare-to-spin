@echo off
rem Opens the Dare to Spin display in its own portrait (9:16) app window, ready for
rem "Window Capture" in TikTok LIVE Studio. Edit the size below to fit your screen.
rem   --window-size=WIDTH,HEIGHT : keep roughly 9:16, plus ~40px of height for the title bar.
set URL=http://localhost:8000/display
start "" msedge --app=%URL% --window-size=540,1000 --window-position=20,20
