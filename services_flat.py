from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import or_
from __init___flat import db
from calculations import allocate_by_year, allocate_by_month
from models_flat import User, Employee, LeaveType, Entitlement, LeaveRecord, Adjustment, Holiday, Setting, AuditLog

DEFAULT_WEEKDAYS=[4,5] # Friday=4, Saturday=5

def seed_defaults():
    if not Setting.query.filter_by(key='weekly_holidays').first():
        db.session.add(Setting(key='weekly_holidays',value='4,5'))
    if not Setting.query.filter_by(key='low_balance_threshold').first():
        db.session.add(Setting(key='low_balance_threshold',value='3'))
    # Seed standard types only when absent; custom administrator-defined types remain intact.
    defaults=[
        ('إجازة شهرية',True,False,True,Decimal('1'),'monthly'),
        ('إجازة سنوية',False,True,True,Decimal('21'),'yearly'),
    ]
    for name,rew,reg,ded,days,period in defaults:
        row=LeaveType.query.filter_by(name=name).first()
        if row is None:
            db.session.add(LeaveType(name=name,reward_allowed=rew,regular_allowed=reg,deducts_balance=ded,entitlement_days=days,entitlement_period=period))
        elif row.entitlement_period == 'manual' and row.entitlement_days == 0:
            row.entitlement_days=days; row.entitlement_period=period
    db.session.commit()

def setting(key, default=''):
    row=Setting.query.filter_by(key=key).first()
    return row.value if row else default

def working_days(start,end):
    if end < start: raise ValueError('تاريخ النهاية يجب ألا يسبق تاريخ البداية.')
    weekdays={int(x) for x in setting('weekly_holidays','4,5').split(',') if x.strip().isdigit()}
    official={h.day for h in Holiday.query.filter_by(active=True).all()}
    n=0; d=start
    while d<=end:
        if d.weekday() not in weekdays and d not in official: n+=1
        d+=timedelta(days=1)
    return Decimal(n)

def calendar_days(start,end):
    if end < start: raise ValueError('تاريخ النهاية يجب ألا يسبق تاريخ البداية.')
    return Decimal((end-start).days + 1)

def calendar_split_by_year(start,end,total=None):
    parts={}; cursor=start
    while cursor<=end:
        stop=min(end,date(cursor.year,12,31)); parts[cursor.year]=Decimal((stop-cursor).days+1); cursor=stop+timedelta(days=1)
    if total is None: return parts
    full=sum(parts.values(),Decimal('0')); result={}; remaining=Decimal(str(total)); keys=list(parts)
    for key in keys[:-1]:
        value=(Decimal(str(total))*parts[key]/full*2).quantize(Decimal('1'))/2; result[key]=value; remaining-=value
    if keys: result[keys[-1]]=remaining
    return result

def calendar_split_by_month(start,end,total=None):
    parts={}; cursor=start
    while cursor<=end:
        stop=min(end,date(cursor.year,cursor.month,__import__('calendar').monthrange(cursor.year,cursor.month)[1])); parts[(cursor.year,cursor.month)]=Decimal((stop-cursor).days+1); cursor=stop+timedelta(days=1)
    if total is None: return parts
    full=sum(parts.values(),Decimal('0')); result={}; remaining=Decimal(str(total)); keys=list(parts)
    for key in keys[:-1]:
        value=(Decimal(str(total))*parts[key]/full*2).quantize(Decimal('1'))/2; result[key]=value; remaining-=value
    if keys: result[keys[-1]]=remaining
    return result

def split_days_by_year(start,end,total=None):
    if total is None:
        # Return the working-day count allocated to each year.
        parts={}; d=start
        while d<=end:
            yend=min(end,date(d.year,12,31)); parts[d.year]=working_days(d,yend); d=yend+timedelta(days=1)
        return parts
    return allocate_by_year(start,end,total,working_days)

def split_days_by_month(start,end,total):
    return allocate_by_month(start,end,total,working_days)

def balance(employee, leave_type, year, month=None, exclude_record_id=None):
    if employee.contract_type=='reward':
        if month is None: month=date.today().month
        # No entitlement for joining month; one day in each later month.
        entitled=(Decimal(leave_type.entitlement_days or 0) if leave_type and leave_type.entitlement_period=='monthly' and (year,month) > (employee.joining_date.year,employee.joining_date.month) else Decimal('0'))
        used=Decimal('0')
        q=LeaveRecord.query.filter_by(employee_id=employee.id,active=True)
        if leave_type is not None: q=q.filter_by(leave_type_id=leave_type.id)
        if exclude_record_id: q=q.filter(LeaveRecord.id!=exclude_record_id)
        for rec in q.filter(LeaveRecord.start_date<=date(year,month,1).replace(day=__import__('calendar').monthrange(year,month)[1]),LeaveRecord.end_date>=date(year,month,1)).all():
            if rec.leave_type.deducts_balance:
                allocations=(calendar_split_by_month(rec.start_date,rec.end_date,Decimal(rec.days)) if getattr(rec.leave_type,'is_unpaid',False) else split_days_by_month(rec.start_date,rec.end_date,Decimal(rec.days)))
                used += allocations.get((year,month),Decimal('0'))
        adjustment_query=Adjustment.query.filter_by(employee_id=employee.id,year=year,month=month)
        if leave_type is not None: adjustment_query=adjustment_query.filter(or_(Adjustment.leave_type_id==leave_type.id,Adjustment.leave_type_id.is_(None)))
        else: adjustment_query=adjustment_query.filter(Adjustment.leave_type_id.is_(None))
        adj=sum((Decimal(a.amount) for a in adjustment_query.all()),Decimal('0'))
        return entitled+adj-used, entitled, used
    ent=Entitlement.query.filter_by(employee_id=employee.id,leave_type_id=leave_type.id,year=year).first()
    # Yearly entitlement is configured on the leave type; manual types use employee entitlements.
    entitled=(Decimal(ent.days) if ent else (Decimal(leave_type.entitlement_days or 0) if leave_type and leave_type.entitlement_period=='yearly' else Decimal('0')))
    used=Decimal('0')
    q=LeaveRecord.query.filter_by(employee_id=employee.id,leave_type_id=leave_type.id,active=True).filter(LeaveRecord.start_date<=date(year,12,31),LeaveRecord.end_date>=date(year,1,1))
    if exclude_record_id: q=q.filter(LeaveRecord.id!=exclude_record_id)
    for rec in q.all():
        parts=(calendar_split_by_year(rec.start_date,rec.end_date,Decimal(rec.days)) if getattr(rec.leave_type,'is_unpaid',False) else split_days_by_year(rec.start_date,rec.end_date,Decimal(rec.days)))
        used += parts.get(year,Decimal('0'))
    adj=sum((Decimal(a.amount) for a in Adjustment.query.filter_by(employee_id=employee.id,leave_type_id=leave_type.id,year=year,month=None).all()),Decimal('0'))
    return entitled+adj-used, entitled, used

def audit(user,action,entity,entity_id,details=''):
    db.session.add(AuditLog(user_id=user.id if user else None,action=action,entity=entity,entity_id=entity_id,details=details))

def save_leave(employee, leave_type, start, end, days, user, notes='', record=None):
    if end<start: raise ValueError('تاريخ النهاية يجب ألا يسبق تاريخ البداية.')
    if start < employee.joining_date:
        raise ValueError('لا يمكن تسجيل إجازة بتاريخ يسبق تاريخ تعيين الموظف.')
    if record is None: record=LeaveRecord()
    conflict=LeaveRecord.query.filter_by(employee_id=employee.id,active=True).filter(LeaveRecord.start_date<=end,LeaveRecord.end_date>=start)
    if record.id: conflict=conflict.filter(LeaveRecord.id!=record.id)
    if conflict.first(): raise ValueError('يوجد تداخل مع إجازة أخرى مسجلة لهذا الموظف.')
    if employee.contract_type=='reward' and not leave_type.reward_allowed: raise ValueError('نوع الإجازة غير متاح لعقد المكافأة الشاملة.')
    if employee.contract_type=='regular' and not leave_type.regular_allowed: raise ValueError('نوع الإجازة غير متاح لعقد التعيين.')
    amount=Decimal(str(days))
    if amount<=0 or amount*2 != (amount*2).to_integral_value(): raise ValueError('عدد الأيام يجب أن يكون أكبر من صفر وبزيادات نصف يوم.')
    available=calendar_days(start,end) if getattr(leave_type,'is_unpaid',False) else working_days(start,end)
    if available <= 0:
        raise ValueError('الفترة المحددة لا تحتوي على أيام قابلة للاحتساب.')
    if amount > available:
        raise ValueError(f'عدد الأيام المدخل ({amount}) أكبر من أيام العمل المتاحة في الفترة ({available}).')
    if leave_type.deducts_balance:
        allocations=(calendar_split_by_year(start,end,amount) if getattr(leave_type,'is_unpaid',False) else split_days_by_year(start,end,amount))
        if employee.contract_type=='reward':
            # Monthly contract: one day per eligible month; calculate working days in each month.
            import calendar
            monthly_allocations=(calendar_split_by_month(start,end,amount) if getattr(leave_type,'is_unpaid',False) else split_days_by_month(start,end,amount))
            d=start
            while d<=end:
                mend=date(d.year,d.month,calendar.monthrange(d.year,d.month)[1])
                charge=monthly_allocations.get((d.year,d.month),Decimal('0'))
                if charge:
                    rem,_,_=balance(employee,leave_type,d.year,d.month,record.id)
                    if charge>rem: raise ValueError(f'الرصيد غير كافٍ في {d.month}/{d.year}. المتاح {rem} يوم.')
                d=mend+timedelta(days=1)
        else:
            for y,charge in allocations.items():
                rem,_,_=balance(employee,leave_type,y,exclude_record_id=record.id)
                if charge>rem: raise ValueError(f'الرصيد غير كافٍ في سنة {y}. المتاح {rem} يوم.')
    record.employee_id=employee.id; record.leave_type_id=leave_type.id
    record.start_date=start; record.end_date=end; record.days=amount; record.notes=notes
    record.active=True; record.created_by=user.id if user else None
    db.session.add(record); db.session.flush()
    audit(user,'تسجيل/تعديل إجازة','leave',record.id, f'{employee.name} - {leave_type.name} - {start} إلى {end} - {amount}')
    db.session.commit(); return record
