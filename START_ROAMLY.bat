@echo off
setlocal

REM Move to the folder where this launcher is saved.
cd /d "%~dp0"

REM Create a separate Python environment for Roamly if it does not exist.
if not exist ".venv\Scripts\python.exe" (
    echo Creating the Roamly virtual environment...
    py -m venv .venv

    if errorlevel 1 (
        echo Could not create the virtual environment.
        echo Install Python 3.11 or newer and try again.
        pause
        exit /b 1
    )
)

REM Check whether the main packages are already installed.
".venv\Scripts\python.exe" -c "import flask, pandas, numpy, sklearn, requests" >nul 2>&1

if errorlevel 1 (
    echo Installing Roamly dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt

    if errorlevel 1 (
        echo Dependency installation failed.
        echo Check your internet connection and try again.
        pause
        exit /b 1
    )
)

REM Start the Flask application.
echo Starting Roamly...
".venv\Scripts\python.exe" app.py
pause
