@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
if not exist .venv\Scripts\python.exe (echo Python 3 fehlt. & pause & exit /b 1)
if not exist .venv\requirements-installed.flag (
  .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  if errorlevel 1 (
    echo Python-Abhaengigkeiten konnten nicht installiert werden.
    pause
    exit /b 1
  )
  echo ready>.venv\requirements-installed.flag
)
start "Sparki Steuerung" http://127.0.0.1:8765
.venv\Scripts\python.exe backend\app.py
if errorlevel 1 pause
