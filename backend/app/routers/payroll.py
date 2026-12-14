"""Payroll for HR (payroll.manage) + payslip PDF (owner or HR)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import payroll_service as ps
from app.audit import write_log
from app.db import get_db
from app.deps import Principal, get_principal, get_staff_in_scope, require_user, scoped_staff
from app.models import PayrollRun, Payslip, SalaryStructure, Staff

router = APIRouter(prefix="/api", tags=["payroll"])


def _run(r: PayrollRun) -> dict:
    return {"id": str(r.id), "period": r.period, "status": r.status, "credit_date": r.credit_date,
            "generated_at": r.generated_at, "generated_by": r.generated_by, "paid_at": r.paid_at, "totals": r.totals or {}}


@router.get("/payroll/runs")
def list_runs(db: Session = Depends(get_db), _: Principal = Depends(require_user("payroll.manage"))):
    return [_run(r) for r in db.query(PayrollRun).order_by(PayrollRun.period.desc()).all()]


class RunIn(BaseModel):
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    regenerate: bool = False


@router.post("/payroll/runs", status_code=201)
def generate_run(body: RunIn, db: Session = Depends(get_db), p: Principal = Depends(require_user("payroll.manage"))):
    """Generate now (normally automatic on the 1st). Regenerate recalculates slips that aren't paid."""
    r = ps.generate(db, body.period, p.actor, body.regenerate)
    db.commit()
    return _run(r)


@router.get("/payroll/runs/{period}")
def run_detail(period: str, db: Session = Depends(get_db), p: Principal = Depends(require_user("payroll.manage"))):
    r = db.query(PayrollRun).filter(PayrollRun.period == period).first()
    if not r:
        raise HTTPException(404, "No payroll for this month")
    allowed = scoped_staff(db, p).with_entities(Staff.id)
    rows = (db.query(Payslip, Staff).join(Staff, Staff.id == Payslip.staff_id)
            .filter(Payslip.run_id == r.id, Payslip.staff_id.in_(allowed.statement)).order_by(Staff.name).all())
    return {"run": _run(r), "payslips": [ps.slip_dict(db, s, st, r) for s, st in rows]}


@router.post("/payroll/runs/{period}/mark-paid")
def mark_paid(period: str, db: Session = Depends(get_db), p: Principal = Depends(require_user("payroll.manage"))):
    r = db.query(PayrollRun).filter(PayrollRun.period == period).first()
    if not r:
        raise HTTPException(404, "No payroll for this month")
    ps.mark_paid(db, r, p.actor)
    db.commit()
    return _run(r)


class ReplyIn(BaseModel):
    reply: str = Field(min_length=2, max_length=512)
    resolve: bool = True


@router.post("/payroll/payslips/{slip_id}/reply")
def reply_query(slip_id: uuid.UUID, body: ReplyIn, db: Session = Depends(get_db),
                p: Principal = Depends(require_user("payroll.manage"))):
    s = db.get(Payslip, slip_id)
    if not s:
        raise HTTPException(404, "Payslip not found")
    get_staff_in_scope(db, p, s.staff_id)
    s.query_reply = body.reply
    if body.resolve and s.status == "query":
        run = db.get(PayrollRun, s.run_id)
        s.status = "paid" if run and run.status == "paid" else "generated"
    write_log(db, p.actor, "payslip_query_reply", "Payslip", s.id, None, body.reply)
    db.commit()
    return ps.slip_dict(db, s)


# ---- salary structure per employee
class SalaryIn(BaseModel):
    monthly_gross: float = Field(gt=0, le=10_000_000)
    basic_pct: float = Field(default=50, ge=10, le=100)
    hra_pct_of_basic: float = Field(default=50, ge=0, le=100)
    pf_enabled: bool = True
    professional_tax: float = Field(default=200, ge=0, le=2500)
    bank_name: str | None = Field(default=None, max_length=96)
    account_number: str | None = Field(default=None, pattern=r"^[0-9]{6,20}$")
    ifsc: str | None = Field(default=None, pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")
    account_holder: str | None = Field(default=None, max_length=128)
    effective_from: date | None = None


@router.get("/staff/{staff_id}/salary")
def get_salary(staff_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_user("payroll.manage"))):
    s = get_staff_in_scope(db, p, staff_id)
    return ps.structure_dict(db.get(SalaryStructure, s.id))


@router.put("/staff/{staff_id}/salary")
def put_salary(staff_id: uuid.UUID, body: SalaryIn, db: Session = Depends(get_db),
               p: Principal = Depends(require_user("payroll.manage"))):
    s = get_staff_in_scope(db, p, staff_id)
    row = db.get(SalaryStructure, s.id) or SalaryStructure(staff_id=s.id)
    before = ps.structure_dict(row) if row.monthly_gross else None
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(row, k, v)
    row.effective_from = body.effective_from or row.effective_from or date.today()
    db.add(row)
    db.flush()
    write_log(db, p.actor, "salary_set", "SalaryStructure", s.id, s.station_id,
              detail={"from_gross": before["monthly_gross"] if before else None, "to_gross": body.monthly_gross})
    db.commit()
    return ps.structure_dict(row)


@router.get("/payslips/{slip_id}/pdf")
def payslip_pdf(slip_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    s = db.get(Payslip, slip_id)
    staff = db.get(Staff, s.staff_id) if s else None
    if not s or not staff:
        raise HTTPException(404, "Payslip not found")
    own = p.user is not None and staff.user_id == p.user.id
    if not own and not (p.can("payroll.manage") and scoped_staff(db, p).filter(Staff.id == staff.id).first()):
        raise HTTPException(404, "Payslip not found")
    return Response(ps.pdf(db, s), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="payslip-{staff.employee_code}-{s.period}.pdf"'})
