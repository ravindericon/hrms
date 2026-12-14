"""Payroll: monthly salary from the salary structure, pro-rated by paid days from the attendance calendar.

  paid days = days in month - loss of pay (absent 1, missing punch 1, half day 0.5, unpaid leave 1, before joining 1)
  Earnings (pro-rated): Basic = basic_pct% of gross, HRA = hra_pct_of_basic% of Basic, Special allowance = rest
  Deductions: PF 12% of earned Basic (Basic capped at 15,000), ESI 0.75% of earned gross if monthly gross <= 21,000,
              Professional tax (flat, when earned gross >= 15,000)
Schedule (scheduler.py): on the 1st of every month at 09:00 the previous month's payslips are generated and every
employee is notified to verify before the credit day (7th); one more reminder the day before; on the credit day the run
is marked paid (payslips with an open query stay on hold).
"""
import calendar as _cal
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import settings_service
from app.attendance_rules import month_calendar
from app.audit import write_log
from app.models import Notification, PayrollRun, Payslip, SalaryStructure, Staff

IST = ZoneInfo("Asia/Kolkata")
PF_RATE, PF_BASIC_CAP, ESI_RATE, ESI_LIMIT = 0.12, 15000.0, 0.0075, 21000.0


def _r(x: float) -> float:
    return float(round(x))


def mask_account(n: str | None) -> str | None:
    return f"XXXXXX{n[-4:]}" if n and len(n) > 4 else n


def structure_dict(s: SalaryStructure | None) -> dict | None:
    if not s:
        return None
    basic = s.monthly_gross * s.basic_pct / 100
    hra = basic * s.hra_pct_of_basic / 100
    return {"staff_id": str(s.staff_id), "monthly_gross": s.monthly_gross, "basic_pct": s.basic_pct,
            "hra_pct_of_basic": s.hra_pct_of_basic, "pf_enabled": s.pf_enabled, "professional_tax": s.professional_tax,
            "bank_name": s.bank_name, "account_number": s.account_number, "ifsc": s.ifsc, "account_holder": s.account_holder,
            "effective_from": s.effective_from, "annual_ctc": _r(s.monthly_gross * 12),
            "breakup": {"basic": _r(basic), "hra": _r(hra), "special": _r(s.monthly_gross - basic - hra)}}


def compute(db: Session, staff: Staff, ss: SalaryStructure, year: int, month: int) -> dict:
    cal = month_calendar(db, staff, year, month, now=datetime.combine(date(year, month, 1) + timedelta(days=40), time(),
                                                                          tzinfo=timezone.utc))
    sm = cal["summary"]
    dim, lop = sm["days_in_month"], sm["lop_days"]
    paid = max(0.0, dim - lop)
    f = paid / dim
    g = ss.monthly_gross
    basic_full = g * ss.basic_pct / 100
    hra_full = basic_full * ss.hra_pct_of_basic / 100
    special_full = max(0.0, g - basic_full - hra_full)
    earnings = [{"name": "Basic", "full": _r(basic_full), "amount": _r(basic_full * f)},
                {"name": "House Rent Allowance", "full": _r(hra_full), "amount": _r(hra_full * f)},
                {"name": "Special Allowance", "full": _r(special_full), "amount": _r(special_full * f)}]
    gross = sum(e["amount"] for e in earnings)
    deductions = []
    if ss.pf_enabled:
        deductions.append({"name": "Provident Fund (12%)", "amount": _r(PF_RATE * min(earnings[0]["amount"], PF_BASIC_CAP))})
    if g <= ESI_LIMIT:
        deductions.append({"name": "ESI (0.75%)", "amount": _r(ESI_RATE * gross)})
    if ss.professional_tax and gross >= 15000:
        deductions.append({"name": "Professional Tax", "amount": _r(ss.professional_tax)})
    total_ded = sum(d["amount"] for d in deductions)
    attendance = {k: sm.get(k, 0) for k in ("present", "half_day", "absent", "missing_punch", "leave", "holiday",
                                             "weekly_off", "late", "not_joined")}
    attendance["worked_hours"] = round(sm["worked_minutes"] / 60, 1)
    return {"days_in_month": dim, "paid_days": round(paid, 1), "lop_days": round(lop, 1), "attendance": attendance,
            "earnings": earnings, "deductions": deductions, "gross_earnings": gross, "total_deductions": total_ded,
            "net_pay": gross - total_ded,
            "bank": {"bank_name": ss.bank_name, "account": mask_account(ss.account_number), "ifsc": ss.ifsc,
                     "account_holder": ss.account_holder or staff.name}}


def credit_date_for(db: Session, period: str) -> date:
    y, m = map(int, period.split("-"))
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    day = int(settings_service.get(db, "salary_credit_day"))
    return date(ny, nm, min(day, _cal.monthrange(ny, nm)[1]))


def generate(db: Session, period: str, actor: str, regenerate: bool = False, today: date | None = None) -> PayrollRun:
    y, m = map(int, period.split("-"))
    today = today or datetime.now(IST).date()
    if (y, m) >= (today.year, today.month):
        raise HTTPException(422, "Payroll can only be generated for a completed month")
    run = db.query(PayrollRun).filter(PayrollRun.period == period).first()
    if run and not regenerate:
        raise HTTPException(409, f"Payroll for {period} already exists")
    if run and run.status == "paid":
        raise HTTPException(409, f"Payroll for {period} is already paid")
    if run is None:
        run = PayrollRun(period=period, credit_date=credit_date_for(db, period), generated_by=actor)
        db.add(run)
        db.flush()
    else:
        run.generated_at, run.generated_by = datetime.now(timezone.utc), actor
    count, net_total, gross_total, queries = 0, 0.0, 0.0, 0
    for staff, ss in (db.query(Staff, SalaryStructure).join(SalaryStructure, SalaryStructure.staff_id == Staff.id)
                      .filter(Staff.status.in_(("active", "inactive"))).all()):
        c = compute(db, staff, ss, y, m)
        slip = db.query(Payslip).filter(Payslip.staff_id == staff.id, Payslip.period == period).first()
        if slip is None:
            slip = Payslip(run_id=run.id, staff_id=staff.id, period=period, **c)
            db.add(slip)
        else:
            for k, v in c.items():
                setattr(slip, k, v)
            if slip.status == "query":
                queries += 1
            else:
                slip.status, slip.employee_verified_at = "generated", None
        db.add(Notification(station_id=staff.station_id, staff_id=staff.id, channel="push", kind="payslip_ready",
                            payload={"period": period, "net_pay": c["net_pay"], "credit_date": str(run.credit_date)}))
        count += 1
        net_total += c["net_pay"]
        gross_total += c["gross_earnings"]
    run.totals = {"employees": count, "gross": gross_total, "net": net_total}
    write_log(db, actor, "payroll_generate", "PayrollRun", run.id, None, period, run.totals)
    return run


def mark_paid(db: Session, run: PayrollRun, actor: str) -> PayrollRun:
    if run.status == "paid":
        raise HTTPException(409, "Already paid")
    now = datetime.now(timezone.utc)
    held = 0
    for slip in db.query(Payslip).filter(Payslip.run_id == run.id).all():
        if slip.status == "query":
            held += 1
            continue
        slip.status, slip.paid_at = "paid", now
    run.status, run.paid_at = "paid", now
    run.totals = {**(run.totals or {}), "on_hold": held}
    write_log(db, actor, "payroll_paid", "PayrollRun", run.id, None, run.period, {"on_hold": held})
    return run


def previous_period(d: date) -> str:
    p = date(d.year, d.month, 1) - timedelta(days=1)
    return f"{p.year:04d}-{p.month:02d}"


def scheduled_tick(db: Session, now: datetime | None = None) -> dict:
    """Called by the scheduler: generate on the 1st (after the configured hour), remind the day before credit,
    mark paid on the credit day."""
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    out = {"payroll_generated": None, "payroll_reminders": 0, "payroll_paid": None}
    gen_day, gen_hour = int(settings_service.get(db, "payroll_generate_day")), int(settings_service.get(db, "payroll_generate_hour"))
    period = previous_period(now.date())
    run = db.query(PayrollRun).filter(PayrollRun.period == period).first()
    if run is None and now.day >= gen_day and now.hour >= gen_hour:
        if not db.query(SalaryStructure).first():
            return out  # nothing to pay yet - don't create an empty run
        run = generate(db, period, "system", today=now.date())
        run.generated_at = now.astimezone(timezone.utc)
        db.commit()
        out["payroll_generated"] = period
    if run is None:
        return out
    if run.status != "paid" and now.date() == run.credit_date - timedelta(days=1) and not (run.totals or {}).get("reminded"):
        for slip in db.query(Payslip).filter(Payslip.run_id == run.id, Payslip.status == "generated").all():
            st = db.get(Staff, slip.staff_id)
            db.add(Notification(station_id=st.station_id, staff_id=st.id, channel="push", kind="payslip_reminder",
                                payload={"period": period, "credit_date": str(run.credit_date)}))
            out["payroll_reminders"] += 1
        run.totals = {**(run.totals or {}), "reminded": True}
        db.commit()
    # auto-credit only runs generated before the credit day (a late catch-up run waits for HR, so employees can verify)
    if (run.status != "paid" and now.date() >= run.credit_date and now.hour >= gen_hour
            and run.generated_at.astimezone(IST).date() < run.credit_date
            and settings_service.get(db, "payroll_auto_mark_paid")):
        mark_paid(db, run, "system")
        db.commit()
        out["payroll_paid"] = period
    return out


def slip_dict(db: Session, s: Payslip, staff: Staff | None = None, run: PayrollRun | None = None) -> dict:
    staff = staff or db.get(Staff, s.staff_id)
    run = run or db.get(PayrollRun, s.run_id)
    y, m = map(int, s.period.split("-"))
    return {"id": str(s.id), "period": s.period, "period_label": f"{_cal.month_name[m]} {y}",
            "staff_id": str(s.staff_id), "staff_name": staff.name if staff else None,
            "employee_code": staff.employee_code if staff else None,
            "department": (staff.custom_fields or {}).get("department") if staff else None,
            "designation": (staff.custom_fields or {}).get("designation") if staff else None,
            "days_in_month": s.days_in_month, "paid_days": s.paid_days, "lop_days": s.lop_days,
            "attendance": s.attendance, "earnings": s.earnings, "deductions": s.deductions,
            "gross_earnings": s.gross_earnings, "total_deductions": s.total_deductions, "net_pay": s.net_pay,
            "bank": s.bank, "status": s.status, "employee_verified_at": s.employee_verified_at,
            "query_text": s.query_text, "query_reply": s.query_reply, "generated_at": s.generated_at,
            "paid_at": s.paid_at, "credit_date": run.credit_date if run else None}


def pdf(db: Session, s: Payslip) -> bytes:
    import io

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    d = slip_dict(db, s)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    st = getSampleStyleSheet()
    navy, blue, line = colors.HexColor("#14181F"), colors.HexColor("#0099E6"), colors.HexColor("#E5E7EB")
    money = lambda v: f"Rs. {v:,.0f}"  # noqa: E731
    head = Table([[Paragraph('<font color="white" size="16"><b>Salary Slip</b></font>', st["Normal"]),
                   Paragraph(f'<font color="white" size="11">{d["period_label"]}</font>', st["Normal"])]],
                 colWidths=[360, 163])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), navy), ("PADDING", (0, 0), (-1, -1), 12),
                              ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    info = Table([["Employee", f'{d["staff_name"]} ({d["employee_code"]})', "Paid days", f'{d["paid_days"]:g} / {d["days_in_month"]}'],
                  ["Department", d["department"] or "-", "Loss of pay", f'{d["lop_days"]:g} day(s)'],
                  ["Designation", d["designation"] or "-", "Bank", f'{d["bank"].get("bank_name") or "-"} {d["bank"].get("account") or ""}'],
                  ["Credit date", str(d["credit_date"] or "-"), "IFSC", d["bank"].get("ifsc") or "-"]],
                 colWidths=[80, 190, 80, 173])
    info.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("TEXTCOLOR", (0, 0), (0, -1), colors.grey),
                              ("TEXTCOLOR", (2, 0), (2, -1), colors.grey), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    rows = [["Earnings", "Full month", "Earned", "Deductions", "Amount"]]
    n = max(len(d["earnings"]), len(d["deductions"]))
    for i in range(n):
        e = d["earnings"][i] if i < len(d["earnings"]) else None
        x = d["deductions"][i] if i < len(d["deductions"]) else None
        rows.append([e["name"] if e else "", money(e["full"]) if e else "", money(e["amount"]) if e else "",
                     x["name"] if x else "", money(x["amount"]) if x else ""])
    rows.append(["Gross earnings", "", money(d["gross_earnings"]), "Total deductions", money(d["total_deductions"])])
    t = Table(rows, colWidths=[130, 80, 80, 140, 93])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")), ("FONTSIZE", (0, 0), (-1, -1), 9),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.5, line), ("ALIGN", (1, 0), (2, -1), "RIGHT"),
                           ("ALIGN", (4, 0), (4, -1), "RIGHT"), ("PADDING", (0, 0), (-1, -1), 6)]))
    net = Table([["Net pay", money(d["net_pay"])]], colWidths=[430, 93])
    net.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), blue), ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
                             ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 12),
                             ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("PADDING", (0, 0), (-1, -1), 10)]))
    a = d["attendance"]
    att = Paragraph(f'<font size="8" color="grey">Attendance: present {a.get("present", 0)}, half day {a.get("half_day", 0)}, '
                    f'absent {a.get("absent", 0)}, missing punch {a.get("missing_punch", 0)}, leave {a.get("leave", 0)}, '
                    f'holidays {a.get("holiday", 0)}, weekly off {a.get("weekly_off", 0)}, worked {a.get("worked_hours", 0)} h. '
                    'This is a system-generated payslip.</font>', st["Normal"])
    doc.build([head, Spacer(1, 12), info, Spacer(1, 12), t, Spacer(1, 10), net, Spacer(1, 12), att])
    return buf.getvalue()
