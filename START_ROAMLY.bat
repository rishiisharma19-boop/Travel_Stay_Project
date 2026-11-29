@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Roamly virtual environment was not found.
  echo Create it or restore your existing .venv folder, then install requirements.txt.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed. Read the error above.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
pause
