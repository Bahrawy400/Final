from datetime import datetime, date
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from __init___flat import db, login_manager

class User(UserMixin, db.Model):
    __tablename__='users'
    id=db.Column(db.Integer, primary_key=True)
    username=db.Column(db.String(80), unique=True, nullable=False)
    password_hash=db.Column(db.String(255), nullable=False)
    role=db.Column(db.String(20), nullable=False, default='admin')
    permissions=db.Column(db.Text, nullable=False, default='{}')

    def has_permission(self, key):
        if self.role == 'admin': return True
        import json
        try: return bool(json.loads(self.permissions or '{}').get(key, False))
        except (TypeError, ValueError): return False
    active=db.Column('is_active_account',db.Boolean, nullable=False, default=True)
    failed_attempts=db.Column(db.Integer, nullable=False, default=0)
    locked_until=db.Column(db.DateTime)
    created_at=db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    def set_password(self,p): self.password_hash=generate_password_hash(p)
    def check_password(self,p): return check_password_hash(self.password_hash,p)
    @property
    def is_active(self): return self.active

@login_manager.user_loader
def load_user(uid): return db.session.get(User,int(uid))

class Employee(db.Model):
    __tablename__='employees'
    id=db.Column(db.Integer,primary_key=True)
    code=db.Column('employee_code',db.String(40),unique=True,nullable=False)
    name=db.Column('full_name',db.String(160),nullable=False)
    department=db.Column(db.String(120),default='')
    job_title=db.Column(db.String(120),default='')
    joining_date=db.Column(db.Date,nullable=False,default=date.today)
    contract_type=db.Column(db.String(20),nullable=False) # reward / regular
    active=db.Column('is_active',db.Boolean,nullable=False,default=True)
    notes=db.Column(db.Text,default='')
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)

class LeaveType(db.Model):
    __tablename__='leave_types'
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column('name_ar',db.String(120),unique=True,nullable=False)
    reward_allowed=db.Column('applies_to_reward',db.Boolean,default=False,nullable=False)
    regular_allowed=db.Column('applies_to_regular',db.Boolean,default=True,nullable=False)
    deducts_balance=db.Column(db.Boolean,default=True,nullable=False)
    active=db.Column('is_active',db.Boolean,default=True,nullable=False)
    description=db.Column(db.Text,default='')
    entitlement_days=db.Column(db.Numeric(8,2),nullable=False,default=0)
    entitlement_period=db.Column(db.String(20),nullable=False,default='manual')
    is_unpaid=db.Column(db.Boolean,nullable=False,default=False)

class Entitlement(db.Model):
    __tablename__='employee_entitlements'
    id=db.Column(db.Integer,primary_key=True)
    employee_id=db.Column(db.Integer,db.ForeignKey('employees.id'),nullable=False)
    leave_type_id=db.Column(db.Integer,db.ForeignKey('leave_types.id'),nullable=False)
    year=db.Column(db.Integer,nullable=False)
    days=db.Column('entitled_days',db.Numeric(8,2),nullable=False,default=0)
    __table_args__=(db.UniqueConstraint('employee_id','leave_type_id','year',name='uq_entitlement'),)
    employee=db.relationship(Employee)
    leave_type=db.relationship(LeaveType)

class LeaveRecord(db.Model):
    __tablename__='leave_records'
    id=db.Column(db.Integer,primary_key=True)
    employee_id=db.Column(db.Integer,db.ForeignKey('employees.id'),nullable=False)
    leave_type_id=db.Column(db.Integer,db.ForeignKey('leave_types.id'),nullable=False)
    start_date=db.Column(db.Date,nullable=False)
    end_date=db.Column(db.Date,nullable=False)
    days=db.Column(db.Numeric(8,2),nullable=False)
    notes=db.Column(db.Text,default='')
    active=db.Column('is_active',db.Boolean,default=True,nullable=False)
    created_by=db.Column(db.Integer,db.ForeignKey('users.id'))
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)
    employee=db.relationship(Employee)
    leave_type=db.relationship(LeaveType)

class Adjustment(db.Model):
    __tablename__='balance_adjustments'
    id=db.Column(db.Integer,primary_key=True)
    employee_id=db.Column(db.Integer,db.ForeignKey('employees.id'),nullable=False)
    leave_type_id=db.Column(db.Integer,db.ForeignKey('leave_types.id'))
    year=db.Column(db.Integer)
    month=db.Column(db.Integer)
    amount=db.Column(db.Numeric(8,2),nullable=False)
    reason=db.Column(db.String(500),nullable=False)
    created_by=db.Column(db.Integer,db.ForeignKey('users.id'))
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)
    employee=db.relationship(Employee)
    leave_type=db.relationship(LeaveType)

class Holiday(db.Model):
    __tablename__='holidays'
    id=db.Column(db.Integer,primary_key=True)
    day=db.Column('holiday_date',db.Date,unique=True,nullable=False)
    name=db.Column(db.String(160),nullable=False)
    active=db.Column('is_active',db.Boolean,default=True,nullable=False)

class Setting(db.Model):
    __tablename__='system_settings'
    id=db.Column(db.Integer,primary_key=True)
    key=db.Column('setting_key',db.String(100),unique=True,nullable=False)
    value=db.Column('setting_value',db.String(500),nullable=False)

class AuditLog(db.Model):
    __tablename__='audit_logs'
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('users.id'))
    action=db.Column(db.String(80),nullable=False)
    entity=db.Column(db.String(80),nullable=False)
    entity_id=db.Column(db.Integer)
    details=db.Column(db.Text,default='')
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)



class MissionRecord(db.Model):
    __tablename__='mission_records'
    id=db.Column(db.Integer,primary_key=True)
    employee_id=db.Column(db.Integer,db.ForeignKey('employees.id'),nullable=False)
    start_date=db.Column(db.Date,nullable=False)
    end_date=db.Column(db.Date,nullable=False)
    days=db.Column(db.Numeric(8,2),nullable=False)
    destination=db.Column(db.String(200),default='')
    notes=db.Column(db.Text,default='')
    active=db.Column(db.Boolean,default=True,nullable=False)
    created_by=db.Column(db.Integer,db.ForeignKey('users.id'))
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)
    employee=db.relationship(Employee)
