@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip install pyinstaller
pyinstaller --noconfirm --clean --onedir --name LeaveManagement --add-data "app\templates;app\templates" --add-data "app\static;app\static" --collect-all flask_sqlalchemy --collect-all flask_wtf --collect-all flask_login serve.py
 echo.
echo Build finished. Test dist\LeaveManagement\LeaveManagement.exe on the target Windows computer.
pause
