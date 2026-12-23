@echo off
cd /d "%~dp0"
call .venv\Scriptsctivate.bat
python run.py
pause
