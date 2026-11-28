@echo off
rem Starts Dare to Spell on Windows. Pass --host 0.0.0.0 to control it from a phone.
cd /d "%~dp0"
where pipenv >nul 2>nul
if errorlevel 1 (
  echo pipenv not found. Install Python 3.11+ from python.org, then run:  pip install pipenv
  pause
  exit /b 1
)
set PIPENV_VENV_IN_PROJECT=1

rem Dependencies need Python 3.11 or newer (64-bit).
python -c "import sys,struct; print('Using Python', sys.version.split()[0], str(struct.calcsize('P')*8)+'-bit'); sys.exit(0 if sys.version_info>=(3,11) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 (
  echo.
  echo Dare to Spell needs 64-bit Python 3.11 or newer ^(3.12 or 3.13 recommended^).
  echo Install it from python.org, then delete the .venv folder here and run this again.
  pause
  exit /b 1
)

pipenv install
if errorlevel 1 (
  echo.
  echo Package installation failed. Run "pipenv install --verbose" to see why, and send me the output.
  pause
  exit /b 1
)
start "" http://localhost:8000/admin
pipenv run python -m app.main %*
pause
