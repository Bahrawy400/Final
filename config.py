import os
import sys
import secrets
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
if os.environ.get('LEAVE_DATA_DIR'):
    DATA_DIR = Path(os.environ['LEAVE_DATA_DIR'])
elif getattr(sys, 'frozen', False) and os.name == 'nt':
    DATA_DIR = Path(os.environ.get('PROGRAMDATA', r'C:\ProgramData')) / 'EmployeeLeaveManagement'
else:
    DATA_DIR = BASE_DIR / 'instance'
DATA_DIR.mkdir(parents=True, exist_ok=True)
SECRET_FILE = DATA_DIR / '.secret_key'
if os.environ.get('LEAVE_APP_SECRET'):
    SECRET_KEY = os.environ['LEAVE_APP_SECRET']
elif SECRET_FILE.exists():
    SECRET_KEY = SECRET_FILE.read_text(encoding='utf-8').strip()
else:
    SECRET_KEY = secrets.token_hex(32)
    SECRET_FILE.write_text(SECRET_KEY, encoding='utf-8')

class Config:
    SECRET_KEY = SECRET_KEY
    DATA_DIR = DATA_DIR
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{(DATA_DIR / 'leave_management.db').as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'connect_args': {'check_same_thread': False, 'timeout': 30}}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 1800
    WTF_CSRF_TIME_LIMIT = None
