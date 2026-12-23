from datetime import datetime, date, timedelta
from decimal import Decimal
from pathlib import Path
import io, csv
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, send_file, abort, session
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import or_, cast, Integer
from __init___flat import db
from models_flat import User, Employee, LeaveType, Entitlement, LeaveRecord, Adjustment, Holiday, Setting, AuditLog, MissionRecord
from services_flat import working_days, balance, save_leave, audit, setting, split_days_by_year, calendar_split_by_year, calendar_days
from calculations import mission_working_days
from werkzeug.security import check_password_hash

main_bp=Blueprint('main',__name__)
auth_bp=Blueprint('auth',__name__,url_prefix='/auth')

PERMISSION_BY_ENDPOINT = {
    'main.dashboard': 'dashboard',
    'main.employees': 'employees', 'main.employee_edit': 'employees', 'main.employee_delete': 'employees',
    'main.leave_types': 'leave_types', 'main.leave_type_edit': 'leave_types', 'main.leave_type_toggle': 'leave_types', 'main.leave_type_delete': 'leave_types',
    'main.entitlements': 'entitlements', 'main.entitlement_delete': 'entitlements', 'main.leaves': 'leaves', 'main.leave_edit': 'leaves', 'main.leave_delete': 'leaves', 'main.leave_delete_permanently': 'leaves',
    'main.missions': 'leaves', 'main.mission_cancel': 'leaves', 'main.balances': 'balances', 'main.adjustments': 'adjustments', 'main.adjustment_delete': 'adjustments',
    'main.reports': 'reports', 'main.export_missions': 'reports', 'main.export_employees': 'reports', 'main.export_leaves': 'reports', 'main.export_leaves_pdf': 'reports', 'main.export_summary': 'reports', 'main.export_summary_pdf': 'reports', 'main.export_missions_pdf': 'reports',
    'main.audit_page': 'audit',
}

def admin_required():
    # Admin has all permissions; data-entry users receive only explicitly granted modules.
    if not current_user.is_authenticated:
        abort(403)
    if current_user.role == 'admin':
        return
    permission = PERMISSION_BY_ENDPOINT.get(request.endpoint)
    if not permission or not current_user.has_permission(permission):
        abort(403)

def admin_only():
    if not current_user.is_authenticated or current_user.role != 'admin':
        abort(403)

def parse_date(v):
    value = (v or '').strip()
    for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError('صيغة التاريخ غير صحيحة. استخدم DD/MM/YYYY مثل 25/12/2026.')

def layout_data(): return {'today':date.today()}

def employee_order(query):
    return query.order_by(cast(Employee.code, Integer), Employee.code)

def first_allowed_url(user):
    if user.role == 'admin': return url_for('main.dashboard')
    order=[('dashboard','main.dashboard'),('employees','main.employees'),('leaves','main.leaves'),('balances','main.balances'),('entitlements','main.entitlements'),('adjustments','main.adjustments'),('leave_types','main.leave_types'),('reports','main.reports'),('audit','main.audit_page')]
    for permission, endpoint in order:
        if user.has_permission(permission): return url_for(endpoint)
    return url_for('main.no_permissions')

@auth_bp.route('/setup',methods=['GET','POST'])
def setup():
    if User.query.first(): return redirect(url_for('auth.login'))
    if request.method=='POST':
        username=request.form.get('username','').strip(); password=request.form.get('password','')
        if len(username)<3 or len(password)<8: flash('اسم المستخدم 3 أحرف على الأقل وكلمة المرور 8 أحرف على الأقل.','danger')
        else:
            u=User(username=username); u.set_password(password); db.session.add(u); db.session.commit(); login_user(u); flash('تم إنشاء حساب المدير.','success'); return redirect(url_for('main.dashboard'))
    return render_template('tpl_setup.html)

@auth_bp.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        u=User.query.filter_by(username=request.form.get('username','').strip()).first()
        now=datetime.utcnow()
        if u and u.locked_until and u.locked_until>now: flash('الحساب مقفل مؤقتًا. حاول لاحقًا.','danger')
        elif u and u.active and u.check_password(request.form.get('password','')):
            u.failed_attempts=0; u.locked_until=None; db.session.commit(); login_user(u); session.permanent=True; return redirect(first_allowed_url(u))
        else:
            if u:
                u.failed_attempts+=1
                if u.failed_attempts>=5: u.locked_until=now+timedelta(minutes=15); u.failed_attempts=0
                db.session.commit()
            flash('اسم المستخدم أو كلمة المرور غير صحيحة.','danger')
    return render_template('tpl_login.html)

@auth_bp.route('/logout')
@login_required
def logout(): logout_user(); return redirect(url_for('auth.login'))

@main_bp.route('/')
@login_required
def dashboard():
    admin_required(); today=date.today()
    employees=employee_order(Employee.query.filter_by(active=True)).all()
    active_leaves=LeaveRecord.query.filter_by(active=True).filter(LeaveRecord.start_date<=today,LeaveRecord.end_date>=today).all()
    active_by_employee={r.employee_id:r for r in active_leaves}
    dashboard_rows=[]
    for e in employees:
        if e.contract_type == 'reward':
            monthly_type=LeaveType.query.filter_by(active=True,entitlement_period='monthly',reward_allowed=True,deducts_balance=True).first()
            rem,ent,used=balance(e,monthly_type,today.year,today.month) if monthly_type else (Decimal('0'),Decimal('0'),Decimal('0'))
        else:
            annual=LeaveType.query.filter_by(name='إجازة سنوية',active=True).first()
            rem,ent,used=balance(e,annual,today.year) if annual else (Decimal('0'),Decimal('0'),Decimal('0'))
        mission_used=sum((Decimal(m.days) for m in MissionRecord.query.filter_by(employee_id=e.id,active=True).filter(MissionRecord.start_date<=today,MissionRecord.end_date>=today).all()),Decimal('0'))
        dashboard_rows.append({'employee':e,'on_leave':active_by_employee.get(e.id),'on_mission':mission_used>0,'entitled':ent,'used':used,'remaining':rem,'mission':mission_used})
    return render_template('tpl_dashboard.html,employees=employees,active_leaves=active_leaves,dashboard_rows=dashboard_rows)

@main_bp.route('/employees',methods=['GET','POST'])
@login_required
def employees():
    admin_required()
    if request.method=='POST':
        e=Employee(code=request.form['code'].strip(),name=request.form['name'].strip(),job_title=request.form.get('job_title',''),joining_date=parse_date(request.form['joining_date']),contract_type=request.form['contract_type'],notes=request.form.get('notes',''))
        db.session.add(e)
        try: db.session.commit(); audit(current_user,'إضافة موظف','employee',e.id,e.name); db.session.commit(); flash('تمت إضافة الموظف.','success')
        except Exception: db.session.rollback(); flash('تعذر الحفظ. تأكد أن كود الموظف غير مكرر.','danger')
        return redirect(url_for('main.employees'))
    q=request.args.get('q','').strip(); query=Employee.query
    if q: query=query.filter(or_(Employee.name.contains(q),Employee.code.contains(q)))
    return render_template('tpl_employees.html,employees=employee_order(query).all())

@main_bp.route('/employees/<int:eid>/edit',methods=['GET','POST'])
@login_required
def employee_edit(eid):
    admin_required(); e=Employee.query.get_or_404(eid)
    if request.method=='POST':
        e.code=request.form['code'].strip(); e.name=request.form['name'].strip(); e.job_title=request.form.get('job_title',''); e.joining_date=parse_date(request.form['joining_date']); e.contract_type=request.form['contract_type']; e.active=bool(request.form.get('active')); e.notes=request.form.get('notes','')
        try: db.session.commit(); audit(current_user,'تعديل موظف','employee',e.id,e.name); db.session.commit(); flash('تم تحديث الموظف.','success'); return redirect(url_for('main.employees'))
        except Exception: db.session.rollback(); flash('تعذر التحديث؛ ربما كود الموظف مستخدم.','danger')
    return render_template('tpl_employee_edit.html,e=e)

@main_bp.route('/leave-types',methods=['GET','POST'])
@login_required
def leave_types():
    admin_only()
    if request.method=='POST':
        name=request.form.get('name','').strip()
        if not name: flash('اسم نوع الإجازة مطلوب.','danger')
        elif LeaveType.query.filter_by(name=name).first(): flash('نوع الإجازة موجود بالفعل.','danger')
        else:
            t=LeaveType(name=name,reward_allowed=bool(request.form.get('reward_allowed')),regular_allowed=bool(request.form.get('regular_allowed')),deducts_balance=bool(request.form.get('deducts_balance')),description=request.form.get('description','').strip(),entitlement_days=Decimal(request.form.get('entitlement_days') or '0'),entitlement_period=request.form.get('entitlement_period','manual'),is_unpaid=bool(request.form.get('is_unpaid')))
            if t.entitlement_days < 0: flash('قيمة الاستحقاق لا يمكن أن تكون سالبة.','danger')
            elif not (t.reward_allowed or t.regular_allowed): flash('اختر فئة أهلية واحدة على الأقل.','danger')
            else:
                db.session.add(t); db.session.commit(); audit(current_user,'إضافة نوع إجازة','leave_type',t.id,t.name); db.session.commit(); flash('تمت إضافة نوع الإجازة.','success')
        return redirect(url_for('main.leave_types'))
    types=LeaveType.query.filter(LeaveType.name!='مأمورية').order_by(LeaveType.active.desc(),LeaveType.name).all()
    return render_template('tpl_leave_types.html,types=types)

@main_bp.route('/leave-types/<int:tid>/edit',methods=['GET','POST'])
@login_required
def leave_type_edit(tid):
    admin_only(); t=LeaveType.query.get_or_404(tid)
    if request.method=='POST':
        name=request.form.get('name','').strip()
        duplicate=LeaveType.query.filter(LeaveType.name==name,LeaveType.id!=t.id).first()
        days=Decimal(t.entitlement_days or 0)
        period=t.entitlement_period
        if not name or duplicate: flash('اسم النوع مطلوب ويجب ألا يكون مكررًا.','danger')
        elif days < 0 or period not in ('monthly','yearly','manual','none'): flash('بيانات الاستحقاق غير صحيحة.','danger')
        elif not (request.form.get('reward_allowed') or request.form.get('regular_allowed')): flash('اختر فئة أهلية واحدة على الأقل.','danger')
        else:
            t.name=name; t.reward_allowed=bool(request.form.get('reward_allowed')); t.regular_allowed=bool(request.form.get('regular_allowed')); t.deducts_balance=bool(request.form.get('deducts_balance')); t.description=request.form.get('description','').strip(); t.is_unpaid=bool(request.form.get('is_unpaid')); t.active=bool(request.form.get('active'))
            db.session.commit(); audit(current_user,'تعديل نوع إجازة','leave_type',t.id,t.name); db.session.commit(); flash('تم تحديث نوع الإجازة.','success'); return redirect(url_for('main.leave_types'))
    return render_template('tpl_leave_type_edit.html,t=t)

@main_bp.route('/leave-types/<int:tid>/toggle',methods=['POST'])
@login_required
def leave_type_toggle(tid):
    admin_only(); t=LeaveType.query.get_or_404(tid); t.active=not t.active; db.session.commit(); audit(current_user,'تغيير حالة نوع إجازة','leave_type',t.id,t.name); db.session.commit(); flash('تم تحديث حالة نوع الإجازة.','success'); return redirect(url_for('main.leave_types'))

@main_bp.route('/entitlements',methods=['GET','POST'])
@login_required
def entitlements():
    admin_required()
    if request.method=='POST':
        eid=int(request.form['employee_id']); tid=int(request.form['leave_type_id']); year=int(request.form['year']); days=Decimal(request.form['days'])
        emp=Employee.query.get_or_404(eid); leave_type=LeaveType.query.get_or_404(tid)
        if emp.contract_type != 'regular':
            flash('الاستحقاقات السنوية مخصصة لموظفي عقد التعيين فقط.','danger')
            return redirect(url_for('main.entitlements'))
        if leave_type.name.strip() in ('إجازة شهرية','إجازة سنوية') or not leave_type.regular_allowed:
            flash('نوع الإجازة غير متاح ضمن الاستحقاقات السنوية لعقد التعيين.','danger')
            return redirect(url_for('main.entitlements'))
        row=Entitlement.query.filter_by(employee_id=eid,leave_type_id=tid,year=year).first()
        if row: row.days=days
        else: db.session.add(Entitlement(employee_id=eid,leave_type_id=tid,year=year,days=days))
        db.session.commit(); audit(current_user,'تحديد استحقاق','entitlement',eid,f'{tid}/{year}: {days}'); db.session.commit(); flash('تم حفظ الاستحقاق.','success'); return redirect(url_for('main.entitlements'))
    rows=Entitlement.query.order_by(Entitlement.year.desc()).all()
    return render_template('tpl_entitlements.html,employees=employee_order(Employee.query.filter_by(active=True,contract_type='regular')).all(),types=LeaveType.query.filter_by(active=True,regular_allowed=True,deducts_balance=True,entitlement_period='manual').order_by(LeaveType.name).all(),rows=rows,year=date.today().year)

@main_bp.route('/leaves',methods=['GET','POST'])
@login_required
def leaves():
    admin_required()
    if request.method=='POST':
        try:
            e=Employee.query.get_or_404(int(request.form['employee_id'])); t=LeaveType.query.get_or_404(int(request.form['leave_type_id']))
            s=parse_date(request.form['start_date']); en=parse_date(request.form['end_date']); days=Decimal(request.form['days']) if request.form.get('days') else (calendar_days(s,en) if getattr(t,'is_unpaid',False) else working_days(s,en))
            save_leave(e,t,s,en,days,current_user,request.form.get('notes',''))
            flash('تم تسجيل الإجازة بنجاح.','success')
        except Exception as ex: db.session.rollback(); flash(str(ex) or 'تعذر تسجيل الإجازة.','danger')
        return redirect(url_for('main.leaves'))
    rows=LeaveRecord.query.join(Employee, LeaveRecord.employee_id == Employee.id).filter(LeaveRecord.active.is_(True)).order_by(cast(Employee.code, Integer), Employee.code, LeaveRecord.start_date.desc()).all()
    return render_template('tpl_leaves.html,rows=rows,employees=employee_order(Employee.query.filter_by(active=True)).all(),types=LeaveType.query.filter(LeaveType.active.is_(True),LeaveType.name!='مأمورية').all())

@main_bp.route('/leaves/<int:lid>/edit',methods=['GET','POST'])
@login_required
def leave_edit(lid):
    admin_required(); r=LeaveRecord.query.get_or_404(lid)
    if request.method=='POST':
        try:
            e=Employee.query.get_or_404(int(request.form['employee_id'])); t=LeaveType.query.get_or_404(int(request.form['leave_type_id']))
            s=parse_date(request.form['start_date']); en=parse_date(request.form['end_date']); days=Decimal(request.form['days']) if request.form.get('days') else (calendar_days(s,en) if getattr(t,'is_unpaid',False) else working_days(s,en))
            save_leave(e,t,s,en,days,current_user,request.form.get('notes',''),record=r)
            flash('تم تحديث الإجازة.','success'); return redirect(url_for('main.leaves'))
        except Exception as ex: db.session.rollback(); flash(str(ex) or 'تعذر تحديث الإجازة.','danger')
    return render_template('tpl_leave_edit.html,r=r,employees=employee_order(Employee.query.filter_by(active=True)).all(),types=LeaveType.query.filter(LeaveType.active.is_(True),LeaveType.name!='مأمورية').all())

@main_bp.route('/leaves/<int:lid>/delete',methods=['POST'])
@login_required
def leave_delete(lid):
    admin_required(); r=LeaveRecord.query.get_or_404(lid); r.active=False; audit(current_user,'حذف إجازة','leave',r.id,'soft delete'); db.session.commit(); flash('تم إلغاء سجل الإجازة مع الاحتفاظ بالتاريخ.','success'); return redirect(url_for('main.leaves'))

@main_bp.route('/balances',methods=['GET','POST'])
@login_required
def balances():
    admin_required()
    year=int(request.args.get('year',date.today().year)); month=int(request.args.get('month',date.today().month))
    if request.method=='POST':
        action=request.form.get('action')
        try:
            e=Employee.query.get_or_404(int(request.form['employee_id']))
            t=LeaveType.query.get_or_404(int(request.form['leave_type_id']))
            target_year=int(request.form.get('year') or year)
            if action=='base':
                if e.contract_type!='regular': raise ValueError('تحديد الرصيد الأساسي اليدوي متاح لموظفي التعيين فقط.')
                days=Decimal(request.form['days'])
                if days<0: raise ValueError('الرصيد الأساسي لا يمكن أن يكون سالبًا.')
                row=Entitlement.query.filter_by(employee_id=e.id,leave_type_id=t.id,year=target_year).first()
                if row: row.days=days
                else: db.session.add(Entitlement(employee_id=e.id,leave_type_id=t.id,year=target_year,days=days))
                audit(current_user,'تحديد الرصيد الأساسي','entitlement',e.id,f'{t.name}/{target_year}: {days}')
            elif action=='adjust':
                amount=Decimal(request.form['amount']); reason=request.form['reason'].strip()
                if amount==0 or not reason: raise ValueError('أدخل قيمة تعديل غير صفرية وسببًا واضحًا.')
                db.session.add(Adjustment(employee_id=e.id,leave_type_id=t.id,year=target_year,amount=amount,reason=reason,created_by=current_user.id))
                audit(current_user,'تعديل رصيد','adjustment',e.id,reason)
            else: raise ValueError('نوع العملية غير معروف.')
            db.session.commit(); flash('تم حفظ بيانات الرصيد.','success')
        except Exception as ex:
            db.session.rollback(); flash(str(ex) or 'تعذر حفظ الرصيد.','danger')
        return redirect(url_for('main.balances',year=target_year,month=month))
    data=[]
    for e in employee_order(Employee.query.filter_by(active=True)).all():
        details=[]
        if e.contract_type=='reward':
            for t in LeaveType.query.filter_by(active=True,reward_allowed=True,deducts_balance=True,entitlement_period='monthly').order_by(LeaveType.name).all():
                rem,ent,used=balance(e,t,year,month); details.append({'name':t.name,'ent':ent,'used':used,'rem':rem,'period':f'{month}/{year}'})
        else:
            for t in LeaveType.query.filter_by(active=True,regular_allowed=True,deducts_balance=True).filter(LeaveType.entitlement_period!='monthly').order_by(LeaveType.name).all():
                rem,ent,used=balance(e,t,year); details.append({'name':t.name,'ent':ent,'used':used,'rem':rem,'period':str(year)})
        data.append({'employee':e,'details':details,'ent':sum((x['ent'] for x in details),Decimal('0')),'used':sum((x['used'] for x in details),Decimal('0')),'rem':sum((x['rem'] for x in details),Decimal('0'))})
    return render_template('tpl_balances.html,data=data,year=year,month=month,employees=employee_order(Employee.query.filter_by(active=True)).all(),types=LeaveType.query.filter_by(active=True,deducts_balance=True).order_by(LeaveType.name).all(),adjustments=Adjustment.query.order_by(Adjustment.created_at.desc()).limit(250).all())

@main_bp.route('/adjustments',methods=['GET','POST'])
@login_required
def adjustments():
    return redirect(url_for('main.balances'))

@main_bp.route('/missions',methods=['GET','POST'])
@login_required
def missions():
    admin_required()
    if request.method=='POST':
        try:
            e=Employee.query.get_or_404(int(request.form['employee_id']))
            start=parse_date(request.form['start_date']); end=parse_date(request.form['end_date'])
            if end<start: raise ValueError('تاريخ النهاية يجب ألا يسبق تاريخ البداية.')
            if start<e.joining_date: raise ValueError('لا يمكن تسجيل مأمورية قبل تاريخ تعيين الموظف.')
            # Mission duration is always calculated automatically; Friday and Saturday are excluded.
            days=mission_working_days(start,end)
            if days<=0: raise ValueError('مدة المأمورية يجب أن تكون أكبر من صفر.')
            conflict=MissionRecord.query.filter_by(employee_id=e.id,active=True).filter(MissionRecord.start_date<=end,MissionRecord.end_date>=start)
            if conflict.first(): raise ValueError('يوجد تداخل مع مأمورية أخرى مسجلة لهذا الموظف.')
            row=MissionRecord(employee_id=e.id,start_date=start,end_date=end,days=days,destination=request.form.get('destination','').strip(),notes=request.form.get('notes','').strip(),created_by=current_user.id)
            db.session.add(row); db.session.flush(); audit(current_user,'تسجيل مأمورية','mission',row.id,f'{e.name}: {start} إلى {end}'); db.session.commit()
            flash('تم تسجيل المأمورية بنجاح.','success')
        except Exception as ex:
            db.session.rollback(); flash(str(ex) or 'تعذر تسجيل المأمورية.','danger')
        return redirect(url_for('main.missions'))
    rows=MissionRecord.query.filter_by(active=True).join(Employee).order_by(cast(Employee.code,Integer),Employee.code,MissionRecord.start_date.desc()).all()
    return render_template('tpl_missions.html,rows=rows,employees=employee_order(Employee.query.filter_by(active=True)).all())

@main_bp.route('/missions/<int:mid>/cancel',methods=['POST'])
@login_required
def mission_cancel(mid):
    admin_required(); row=MissionRecord.query.get_or_404(mid); row.active=False
    audit(current_user,'إلغاء مأمورية','mission',row.id,row.employee.name); db.session.commit()
    flash('تم إلغاء المأمورية مع الاحتفاظ بالسجل.','success')
    return redirect(url_for('main.missions'))

@main_bp.route('/reports')
@login_required
def reports():
    admin_required(); return render_template('tpl_reports.html)

@main_bp.route('/export/employees.xlsx')
@login_required
def export_employees():
    admin_required()
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment
    wb=Workbook(); ws=wb.active; ws.title='الموظفون'; ws.sheet_view.rightToLeft=True
    headers=['رقم الموظف','اسم الموظف','الإدارة','الوظيفة','تاريخ التعيين','نوع التعاقد','الحالة']
    ws.append(headers)
    for e in employee_order(Employee.query): ws.append([e.code,e.name,e.job_title,e.joining_date.strftime('%d/%m/%Y'),'مكافأة شاملة' if e.contract_type=='reward' else 'التعيين','نشط' if e.active else 'غير نشط'])
    for c in ws[1]: c.fill=PatternFill('solid',fgColor='142B4A'); c.font=Font(color='FFFFFF',bold=True); c.alignment=Alignment(horizontal='right')
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment=Alignment(horizontal='right'); c.fill=PatternFill('solid',fgColor='F2F5F9')
    for col,width in {'A':16,'B':28,'C':20,'D':20,'E':16,'F':18,'G':14}.items(): ws.column_dimensions[col].width=width
    out=io.BytesIO(); wb.save(out); out.seek(0); return send_file(out,as_attachment=True,download_name='employees.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

def _leave_rows():
    rows=[]
    for r in LeaveRecord.query.join(Employee, LeaveRecord.employee_id == Employee.id).filter(LeaveRecord.active.is_(True), LeaveRecord.leave_type.has(LeaveType.name!='مأمورية')).order_by(cast(Employee.code, Integer), Employee.code, LeaveRecord.start_date):
        rows.append([0,r.notes,float(r.days),r.end_date.strftime('%d/%m/%Y'),r.start_date.strftime('%d/%m/%Y'),r.leave_type.name,r.employee.name,r.employee.code])
    return rows

def _employee_totals(year,month):
    result=[]
    for e in employee_order(Employee.query.filter_by(active=True)):
        ent=used=remaining=Decimal('0')
        if e.contract_type=='reward':
            reward_types=LeaveType.query.filter_by(active=True,reward_allowed=True,deducts_balance=True,entitlement_period='monthly').all()
            for reward_type in reward_types:
                rem,en,u=balance(e,reward_type,year,month); ent+=en; used+=u; remaining+=rem
        else:
            for t in LeaveType.query.filter_by(active=True,regular_allowed=True,deducts_balance=True).filter(LeaveType.name!='إجازة شهرية').all():
                rem,en,u=balance(e,t,year); ent+=en; used+=u; remaining+=rem
        mission_days=sum((Decimal(m.days) for m in MissionRecord.query.filter_by(employee_id=e.id,active=True).filter(MissionRecord.start_date<=date(year,12,31),MissionRecord.end_date>=date(year,1,1)).all()),Decimal('0'))
        result.append([float(remaining),float(used),float(ent),float(mission_days),'مكافأة شاملة' if e.contract_type=='reward' else 'التعيين',e.name,e.code])
    return result

def _excel_report(title,headers,rows,filename):
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment
    wb=Workbook(); ws=wb.active; ws.title=title[:31]; ws.sheet_view.rightToLeft=True; ws.append(headers)
    for row in rows: ws.append(row)
    for c in ws[1]: c.fill=PatternFill('solid',fgColor='142B4A'); c.font=Font(color='FFFFFF',bold=True); c.alignment=Alignment(horizontal='right',wrap_text=True)
    for ridx,row in enumerate(ws.iter_rows(min_row=2),start=1):
        for c in row: c.alignment=Alignment(horizontal='right',vertical='center'); c.fill=PatternFill('solid',fgColor='F2F5F9' if ridx%2==1 else 'FFFFFF')
    for col in ws.columns:
        letter=col[0].column_letter; ws.column_dimensions[letter].width=min(30,max(13,max(len(str(c.value or '')) for c in col)+2))
    out=io.BytesIO(); wb.save(out); out.seek(0); return send_file(out,as_attachment=True,download_name=filename,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@main_bp.route('/export/leaves.xlsx')
@login_required
def export_leaves():
    admin_required(); rows=[[r.employee.code,r.employee.name,r.leave_type.name,float(r.days) if r.leave_type.name=='مأمورية' else 0,r.start_date.strftime('%d/%m/%Y'),r.end_date.strftime('%d/%m/%Y'),float(r.days),r.notes] for r in LeaveRecord.query.join(Employee, LeaveRecord.employee_id == Employee.id).filter(LeaveRecord.active.is_(True), LeaveRecord.leave_type.has(LeaveType.name!='مأمورية')).order_by(cast(Employee.code, Integer), Employee.code, LeaveRecord.start_date)]
    return _excel_report('الإجازات',['رقم الموظف','اسم الموظف','نوع الإجازة','أيام المأمورية','من','إلى','الأيام','ملاحظات'],rows,'leave_report.xlsx')

@main_bp.route('/export/missions.xlsx')
@login_required
def export_missions():
    admin_required()
    rows=[]
    for m in MissionRecord.query.join(Employee).filter(MissionRecord.active.is_(True)).order_by(cast(Employee.code,Integer),Employee.code,MissionRecord.start_date):
        rows.append([m.employee.code,m.employee.name,m.start_date.strftime('%d/%m/%Y'),m.end_date.strftime('%d/%m/%Y'),float(m.days),m.destination,m.notes])
    return _excel_report('المأموريات',['رقم الموظف','اسم الموظف','من','إلى','المدة','الجهة','ملاحظات'],rows,'missions_report.xlsx')


@main_bp.route('/export/missions.pdf')
@login_required
def export_missions_pdf():
    admin_required()
    rows=[]
    for m in MissionRecord.query.join(Employee).filter(MissionRecord.active.is_(True)).order_by(cast(Employee.code,Integer),Employee.code,MissionRecord.start_date):
        rows.append([m.notes or '',m.destination or '',float(m.days),m.end_date.strftime('%d/%m/%Y'),m.start_date.strftime('%d/%m/%Y'),m.employee.name,m.employee.code])
    try:
        return _pdf_report('تقرير المأموريات',['ملاحظات','جهة المأمورية','المدة','إلى','من','اسم الموظف','رقم الموظف'],rows,'missions_report.pdf',[120,115,48,65,65,135,65])
    except Exception as ex:
        flash(str(ex),'danger')
        return redirect(url_for('main.reports'))

@main_bp.route('/export/summary.xlsx')
@login_required
def export_summary():
    admin_required(); year=int(request.args.get('year',date.today().year)); month=int(request.args.get('month',date.today().month))
    rows=[[r[6],r[5],r[4],r[2],r[1],r[0],r[3]] for r in _employee_totals(year,month)]
    return _excel_report('إجمالي الأرصدة',['رقم الموظف','اسم الموظف','نوع التعاقد','إجمالي الاستحقاق','الأيام المستخدمة','الأيام المتبقية','أيام المأمورية'],rows,'employee_totals.xlsx')

def _pdf_report(title,headers,rows,filename,widths):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import arabic_reshaper
    from bidi.algorithm import get_display
    font_candidates=[Path(r'C:\Windows\Fonts\arial.ttf'),Path(r'C:\Windows\Fonts\tahoma.ttf')]
    font_path=next((x for x in font_candidates if x.exists()),None)
    if not font_path: raise RuntimeError('لم يتم العثور على خط عربي في مجلد Windows Fonts.')
    if 'Arabic' not in pdfmetrics.getRegisteredFontNames(): pdfmetrics.registerFont(TTFont('Arabic',str(font_path)))
    shape=lambda value:get_display(arabic_reshaper.reshape(str(value or '')))
    out=io.BytesIO(); doc=SimpleDocTemplate(out,pagesize=landscape(A4),rightMargin=20,leftMargin=20,topMargin=22,bottomMargin=22)
    style=ParagraphStyle('Arabic',fontName='Arabic',fontSize=8,leading=11,alignment=2)
    story=[Paragraph(shape(title),ParagraphStyle('TitleAr',parent=style,fontSize=15,leading=20)),Spacer(1,10)]
    header_style=ParagraphStyle('HeaderWhite',parent=style,textColor=colors.HexColor('#FFFFFF'))
    data=[[Paragraph(shape(x),header_style) for x in headers]]
    data += [[Paragraph(shape(v),style) for v in row] for row in rows]
    table=Table(data,repeatRows=1,colWidths=widths)
    commands=[('BACKGROUND',(0,0),(-1,0),colors.HexColor('#142b4a')),('TEXTCOLOR',(0,0),(-1,0),colors.HexColor('#FFFFFF')),('TEXTCOLOR',(0,0),(-1,0),colors.HexColor('#FFFFFF')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#d9e0e8')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ALIGN',(0,0),(-1,-1),'RIGHT')]
    for ridx in range(1,len(data)):
        if ridx%2==0: commands.append(('BACKGROUND',(0,ridx),(-1,ridx),colors.HexColor('#f2f5f9')))
    table.setStyle(TableStyle(commands)); story.append(table); doc.build(story); out.seek(0)
    return send_file(out,as_attachment=True,download_name=filename,mimetype='application/pdf')

@main_bp.route('/export/leaves.pdf')
@login_required
def export_leaves_pdf():
    admin_required()
    try: return _pdf_report('تقرير سجل إجازات الموظفين',['أيام المأمورية','ملاحظات','الأيام','إلى','من','نوع الإجازة','اسم الموظف','رقم الموظف'],_leave_rows(),'leave_report.pdf',[75,120,45,65,65,95,130,75])
    except Exception as ex: flash(str(ex),'danger'); return redirect(url_for('main.reports'))

@main_bp.route('/export/summary.pdf')
@login_required
def export_summary_pdf():
    admin_required(); year=int(request.args.get('year',date.today().year)); month=int(request.args.get('month',date.today().month))
    rows=_employee_totals(year,month)
    try: return _pdf_report(f'إجمالي أرصدة الموظفين - {year}/{month}',['أيام المأمورية','المتبقي','المستخدم','المستحق','نوع التعاقد','اسم الموظف','رقم الموظف'],[[r[3],r[0],r[1],r[2],r[4],r[5],r[6]] for r in rows],'employee_totals.pdf',[75,75,75,75,105,150,80])
    except Exception as ex: flash(str(ex),'danger'); return redirect(url_for('main.reports'))

@main_bp.route('/no-permissions')
@login_required
def no_permissions():
    return render_template('tpl_no_permissions.html)

@main_bp.route('/users',methods=['GET','POST'])
@login_required
def users():
    admin_only()
    if request.method=='POST':
        username=request.form.get('username','').strip(); password=request.form.get('password','')
        role=request.form.get('role','data_entry')
        allowed_permissions={'dashboard','employees','leaves','balances','entitlements','adjustments','leave_types','reports','audit'}
        selected={key: True for key in request.form.getlist('permissions') if key in allowed_permissions}
        if len(username)<3 or len(password)<8:
            flash('اسم المستخدم 3 أحرف على الأقل وكلمة المرور 8 أحرف على الأقل.','danger')
        elif role not in ('admin','data_entry'):
            flash('نوع الحساب غير صحيح.','danger')
        elif User.query.filter_by(username=username).first():
            flash('اسم المستخدم مستخدم بالفعل.','danger')
        else:
            import json
            u=User(username=username,role=role,permissions=json.dumps(selected,ensure_ascii=False)); u.set_password(password); db.session.add(u); db.session.commit(); audit(current_user,'إنشاء حساب مستخدم','user',u.id,username); db.session.commit(); flash('تم إنشاء حساب المستخدم.','success')
        return redirect(url_for('main.users'))
    return render_template('tpl_users.html,users=User.query.order_by(User.username).all())

@main_bp.route('/users/<int:uid>/permissions',methods=['POST'])
@login_required
def user_permissions(uid):
    admin_only(); u=User.query.get_or_404(uid)
    if u.role == 'admin':
        flash('حساب المدير لديه جميع الصلاحيات تلقائيًا.','info')
    else:
        import json
        allowed={'dashboard','employees','leaves','balances','entitlements','adjustments','leave_types','reports','audit'}
        u.permissions=json.dumps({k: True for k in request.form.getlist('permissions') if k in allowed},ensure_ascii=False)
        db.session.commit(); audit(current_user,'تعديل صلاحيات مستخدم','user',u.id,u.username); db.session.commit()
        flash('تم تحديث الصلاحيات.','success')
    return redirect(url_for('main.users'))

@main_bp.route('/users/<int:uid>/toggle',methods=['POST'])
@login_required
def user_toggle(uid):
    admin_only(); u=User.query.get_or_404(uid)
    if u.id==current_user.id: flash('لا يمكن إيقاف حسابك الحالي.','danger')
    else: u.active=not u.active; db.session.commit(); flash('تم تحديث حالة الحساب.','success')
    return redirect(url_for('main.users'))

@main_bp.route('/audit')
@login_required
def audit_page():
    admin_required(); rows=AuditLog.query.order_by(AuditLog.created_at.desc()).limit(300).all()
    return render_template('tpl_audit.html,rows=rows)

@main_bp.app_context_processor
def inject_globals(): return {'current_year':date.today().year, 'current_month':date.today().month, 'can_access': lambda key: current_user.is_authenticated and current_user.has_permission(key)}

# Permanent deletion endpoints: restricted to administrators and guarded against orphaning history.
@main_bp.route('/employees/<int:eid>/delete', methods=['POST'])
@login_required
def employee_delete(eid):
    admin_only(); e=Employee.query.get_or_404(eid)
    if LeaveRecord.query.filter_by(employee_id=e.id).first() or Entitlement.query.filter_by(employee_id=e.id).first() or Adjustment.query.filter_by(employee_id=e.id).first():
        flash('لا يمكن حذف الموظف لوجود إجازات أو استحقاقات أو تعديلات رصيد مرتبطة به. يمكنك إيقافه بدلًا من ذلك.','danger')
    else:
        name=e.name; db.session.delete(e); db.session.commit(); audit(current_user,'حذف موظف','employee',eid,name); db.session.commit(); flash('تم حذف الموظف.','success')
    return redirect(url_for('main.employees'))

@main_bp.route('/leave-types/<int:tid>/delete', methods=['POST'])
@login_required
def leave_type_delete(tid):
    admin_only(); t=LeaveType.query.get_or_404(tid)
    if LeaveRecord.query.filter_by(leave_type_id=t.id).first() or Entitlement.query.filter_by(leave_type_id=t.id).first() or Adjustment.query.filter_by(leave_type_id=t.id).first():
        flash('لا يمكن حذف نوع الإجازة لوجود سجلات مرتبطة به. يمكنك إيقافه بدلًا من ذلك.','danger')
    else:
        name=t.name; db.session.delete(t); db.session.commit(); audit(current_user,'حذف نوع إجازة','leave_type',tid,name); db.session.commit(); flash('تم حذف نوع الإجازة.','success')
    return redirect(url_for('main.leave_types'))

@main_bp.route('/entitlements/<int:rid>/delete', methods=['POST'])
@login_required
def entitlement_delete(rid):
    admin_only(); row=Entitlement.query.get_or_404(rid); eid=row.employee_id; details=f'{row.leave_type.name}/{row.year}/{row.days}'
    db.session.delete(row); db.session.commit(); audit(current_user,'حذف استحقاق','entitlement',eid,details); db.session.commit(); flash('تم حذف الاستحقاق.','success'); return redirect(url_for('main.entitlements'))

@main_bp.route('/adjustments/<int:aid>/delete', methods=['POST'])
@login_required
def adjustment_delete(aid):
    admin_only(); row=Adjustment.query.get_or_404(aid); eid=row.employee_id; details=row.reason
    db.session.delete(row); db.session.commit(); audit(current_user,'حذف تعديل رصيد','adjustment',eid,details); db.session.commit(); flash('تم حذف تعديل الرصيد.','success'); return redirect(url_for('main.adjustments'))

@main_bp.route('/leaves/<int:lid>/delete-permanently', methods=['POST'])
@login_required
def leave_delete_permanently(lid):
    admin_only(); row=LeaveRecord.query.get_or_404(lid); details=f'{row.employee.name} {row.start_date} - {row.end_date}'
    db.session.delete(row); db.session.commit(); audit(current_user,'حذف نهائي لسجل إجازة','leave',lid,details); db.session.commit(); flash('تم حذف سجل الإجازة نهائيًا.','success'); return redirect(url_for('main.leaves'))

@main_bp.route('/users/<int:uid>/delete', methods=['POST'])
@login_required
def user_delete(uid):
    admin_only(); u=User.query.get_or_404(uid)
    if u.id == current_user.id:
        flash('لا يمكنك حذف حسابك الحالي.','danger')
    elif u.role == 'admin' and User.query.filter_by(role='admin',active=True).count() <= 1:
        flash('لا يمكن حذف آخر حساب مدير نشط.','danger')
    else:
        # Preserve historical records while detaching the account being removed.
        name=u.username
        AuditLog.query.filter_by(user_id=u.id).update({AuditLog.user_id: None})
        LeaveRecord.query.filter_by(created_by=u.id).update({LeaveRecord.created_by: None})
        Adjustment.query.filter_by(created_by=u.id).update({Adjustment.created_by: None})
        db.session.delete(u); db.session.commit(); audit(current_user,'حذف حساب مستخدم','user',uid,name); db.session.commit(); flash('تم حذف الحساب مع الاحتفاظ بسجل العمليات والمعاملات السابقة.','success')
    return redirect(url_for('main.users'))

