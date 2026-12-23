@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creating Python environment...
  py -3 -m venv .venv
)
call .venv\Scripts\activate.bat
python -c "import flask, flask_sqlalchemy, flask_login, flask_wtf, waitress" >nul 2>&1
if errorlevel 1 (
  echo Installing required packages. First setup needs internet or locally cached wheels.
  python -m pip install -r requirements.txt
  if errorlevel 1 (echo Package installation failed. See README_AR.md & pause & exit /b 1)
)
python serve.py
pause
