@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating the project virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Could not create the virtual environment. Install Python 3 and try again.
    pause
    exit /b 1
  )
)

set "PYTHON=%CD%\.venv\Scripts\python.exe"
"%PYTHON%" -c "import flask, flask_wtf, dotenv" >nul 2>nul
if errorlevel 1 (
  echo Installing StudentPulse AI dependencies...
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed.
    pause
    exit /b 1
  )
)

echo Starting StudentPulse AI at http://127.0.0.1:5000
"%PYTHON%" app.py
if errorlevel 1 pause
