@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\\Scripts\\python.exe" (
  echo Creating Roamly virtual environment...
  py -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment. Install Python 3.11+ and try again.
    pause
    exit /b 1
  )
)

".venv\\Scripts\\python.exe" -c "import flask, pandas, numpy, sklearn" >nul 2>&1
if errorlevel 1 (
  echo Installing Roamly dependencies for the first time...
  ".venv\\Scripts\\python.exe" -m pip install --upgrade pip
  ".venv\\Scripts\\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed. Check your internet connection and try again.
    pause
    exit /b 1
  )
)

echo Starting Roamly...
".venv\\Scripts\\python.exe" app.py
pause
