@echo off
rem Starts the Wheel of Fortune server on Windows. Pass --host 0.0.0.0 to control it from a phone.
cd /d "%~dp0"
where pipenv >nul 2>nul
if errorlevel 1 (
  echo pipenv not found. Install Python 3.10+ from python.org, then run:  pip install pipenv
  pause
  exit /b 1
)
set PIPENV_VENV_IN_PROJECT=1
pipenv install || (pause & exit /b 1)
start "" http://localhost:8000/admin
pipenv run python -m app.main %*
pause
