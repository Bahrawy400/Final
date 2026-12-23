from flask import Flask, send_from_directory, abort
from pathlib import Path
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

def create_app(config_class=Config):
    app = Flask(__name__, instance_path=str(config_class.DATA_DIR), instance_relative_config=True, template_folder='.')
    app.config.from_object(config_class)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'يرجى تسجيل الدخول أولاً.'
    login_manager.login_message_category = 'warning'
    csrf.init_app(app)
    import models_flat as models
    from routes_flat import main_bp, auth_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    with app.app_context():
        from sqlalchemy import event
        @event.listens_for(db.engine, 'connect')
        def configure_sqlite(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute('PRAGMA foreign_keys=ON')
            cursor.execute('PRAGMA busy_timeout=30000')
            cursor.execute('PRAGMA journal_mode=WAL')
            cursor.close()
        db.create_all()
        # Move legacy mission records out of leave accounting into their own table.
        from models_flat import MissionRecord, LeaveRecord, LeaveType
        legacy_mission = LeaveType.query.filter_by(name='مأمورية').first()
        if legacy_mission:
            for old in LeaveRecord.query.filter_by(leave_type_id=legacy_mission.id).all():
                if not MissionRecord.query.filter_by(employee_id=old.employee_id, start_date=old.start_date, end_date=old.end_date, created_at=old.created_at).first():
                    db.session.add(MissionRecord(employee_id=old.employee_id, start_date=old.start_date,
                        end_date=old.end_date, days=old.days, notes=old.notes, active=old.active,
                        created_by=old.created_by, created_at=old.created_at))
                db.session.delete(old)
            legacy_mission.active=False
            db.session.commit()
        # Lightweight additive migration for databases created by the earlier starter ZIP.
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        existing = set(inspector.get_table_names())
        additions = {
            'users': [('failed_attempts', 'INTEGER NOT NULL DEFAULT 0'), ('locked_until', 'DATETIME'), ('permissions', "TEXT NOT NULL DEFAULT '{}'")],
            'leave_types': [('entitlement_days', 'NUMERIC(8,2) NOT NULL DEFAULT 0'), ('entitlement_period', "VARCHAR(20) NOT NULL DEFAULT 'manual'"), ('is_unpaid', 'BOOLEAN NOT NULL DEFAULT 0')],
        }
        with db.engine.begin() as conn:
            for table, columns in additions.items():
                if table in existing:
                    present = {c['name'] for c in inspect(db.engine).get_columns(table)}
                    for column, declaration in columns:
                        if column not in present:
                            conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {declaration}'))
        from services_flat import seed_defaults
        seed_defaults()
    @app.route('/flat-static/<path:filename>')
    def flat_static(filename):
        allowed = {'css/style.css': 'asset_style.css', 'img/electricity-logo.svg': 'asset_electricity-logo.svg',
                   'img/company-logo.png': 'asset_company-logo.png', 'js/app.js': 'asset_app.js'}
        target = allowed.get(filename)
        if not target:
            abort(404)
        return send_from_directory(str(Path(__file__).resolve().parent), target)
    return app
