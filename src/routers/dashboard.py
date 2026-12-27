from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
import json

from database import get_db
from dependencies import get_current_user_web
from models import (
    Document, Notification, User, OutpatientRecord, MedicalRecord,
    StockTransaction, Medication, Unit, Serviceman, TreatmentRecord
)
from schemas import CLASSIFICATIONS
from core.config import STATUS_LABELS
from core.templates import render
from utils import utc_now, can_view_classification
import pdf_reports

from models import (
    Document, Notification, User, OutpatientRecord, MedicalRecord,
    StockTransaction, Medication, Unit, Serviceman, TreatmentRecord
)

router = APIRouter(tags=["Dashboard"])


def _parse_dates(start_date: str, end_date: str):
    start = None
    end = None
    if start_date:
        try: start = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError: pass
    if end_date:
        try: end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError: pass
    return start, end


def _fmt_date(v) -> str:
    if not v:
        return "..."
    try:
        if isinstance(v, str):
            return datetime.strptime(v, "%Y-%m-%d").strftime("%d.%m.%Y")
        return v.strftime("%d.%m.%Y")
    except Exception:
        return str(v)


def _collect_unit_ids(db: Session, root_id: int, include_children: bool = True) -> list[int]:
    ids = [root_id]
    if not include_children:
        return ids
    frontier = [root_id]
    while frontier:
        children = db.query(Unit.id).filter(Unit.parent_id.in_(frontier)).all()
        child_ids = [c[0] for c in children if c[0] not in ids]
        if not child_ids:
            break
        ids.extend(child_ids)
        frontier = child_ids
    return ids


def _unit_report_data(db: Session, unit: Unit, start, end, include_children: bool):
    unit_ids = _collect_unit_ids(db, unit.id, include_children)

    servicemen = (
        db.query(Serviceman)
        .filter(Serviceman.is_active.is_(True), Serviceman.unit_id.in_(unit_ids))
        .order_by(Serviceman.full_name)
        .all()
    )

    med_q = (
        db.query(MedicalRecord)
        .join(Serviceman, MedicalRecord.serviceman_id == Serviceman.id)
        .options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
        .filter(Serviceman.unit_id.in_(unit_ids))
    )
    date_med = func.coalesce(MedicalRecord.visit_date, func.date(MedicalRecord.created_at))
    if start: med_q = med_q.filter(date_med >= start)
    if end: med_q = med_q.filter(date_med <= end)
    medicals = med_q.order_by(date_med.desc(), MedicalRecord.id.desc()).all()

    out_q = (
        db.query(OutpatientRecord)
        .join(Serviceman, OutpatientRecord.serviceman_id == Serviceman.id)
        .options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
        .filter(Serviceman.unit_id.in_(unit_ids))
    )
    if start: out_q = out_q.filter(OutpatientRecord.visit_date >= start)
    if end: out_q = out_q.filter(OutpatientRecord.visit_date <= end)
    outpatients = out_q.order_by(OutpatientRecord.visit_date.desc(), OutpatientRecord.id.desc()).all()

    disp_q = (
        db.query(StockTransaction)
        .join(Serviceman, StockTransaction.serviceman_id == Serviceman.id)
        .options(
            joinedload(StockTransaction.medication),
            joinedload(StockTransaction.serviceman),
            joinedload(StockTransaction.user),
        )
        .filter(Serviceman.unit_id.in_(unit_ids), StockTransaction.amount < 0)
    )
    if start: disp_q = disp_q.filter(func.date(StockTransaction.created_at) >= start)
    if end: disp_q = disp_q.filter(func.date(StockTransaction.created_at) <= end)
    dispenses = disp_q.order_by(StockTransaction.created_at.desc()).all()

    plan_q = (
        db.query(TreatmentRecord)
        .join(Serviceman, TreatmentRecord.serviceman_id == Serviceman.id)
        .options(joinedload(TreatmentRecord.serviceman), joinedload(TreatmentRecord.doctor))
        .filter(Serviceman.unit_id.in_(unit_ids))
    )
    date_plan = func.coalesce(TreatmentRecord.start_date, func.date(TreatmentRecord.created_at))
    if start: plan_q = plan_q.filter(date_plan >= start)
    if end: plan_q = plan_q.filter(date_plan <= end)
    plans = plan_q.order_by(date_plan.desc(), TreatmentRecord.id.desc()).all()

    plans_view = []
    for p in plans:
        try:
            diags = json.loads(p.diagnoses) if p.diagnoses else []
            diags_text = ", ".join(diags) if isinstance(diags, list) else str(p.diagnoses)
        except Exception:
            diags_text = p.diagnoses or ""
        plans_view.append({
            "id": p.id,
            "date": p.start_date or (p.created_at.date() if p.created_at else None),
            "serviceman": p.serviceman.full_name if p.serviceman else "—",
            "doctor": (p.doctor.full_name or p.doctor.username) if p.doctor else "—",
            "diagnoses": diags_text or "—",
        })

    return {
        "unit_ids": unit_ids,
        "servicemen": servicemen,
        "medicals": medicals,
        "outpatients": outpatients,
        "dispenses": dispenses,
        "plans": plans_view,
        "counts": {
            "servicemen": len(servicemen),
            "medicals": len(medicals),
            "outpatients": len(outpatients),
            "dispenses": len(dispenses),
            "plans": len(plans_view),
        },
    }


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    accessible = [c for c in CLASSIFICATIONS if can_view_classification(current_user, c)]
    base_query = db.query(Document).filter(Document.classification.in_(accessible))

    total = base_query.count()
    last_week = base_query.filter(Document.created_at >= utc_now() - timedelta(days=7)).count()
    on_review = base_query.filter(Document.status == "review").count()
    recent = base_query.options(joinedload(Document.author), joinedload(Document.target_unit)).order_by(Document.created_at.desc()).limit(10).all()
    unread_notifications = db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).count()

    return render("dashboard.html", request, current_user=current_user,
                  stats={"total": total, "last_week": last_week, "on_review": on_review},
                  documents=recent, status_labels=STATUS_LABELS,
                  unread_notifications=unread_notifications,
                  message=request.query_params.get("message"),
                  error=request.query_params.get("error"))


@router.get("/reports", response_class=HTMLResponse)
async def reports_page(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    report_type: str = "all",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)

    outpatients = []
    medicals = []
    meds = []

    if report_type in ["all", "outpatient"]:
        q_outpatient = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
        if start: q_outpatient = q_outpatient.filter(OutpatientRecord.visit_date >= start)
        if end: q_outpatient = q_outpatient.filter(OutpatientRecord.visit_date <= end)
        outpatients = q_outpatient.order_by(OutpatientRecord.visit_date.desc()).all()

    if report_type in ["all", "medical"]:
        q_medical = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
        date_med = func.coalesce(MedicalRecord.visit_date, func.date(MedicalRecord.created_at))
        if start: q_medical = q_medical.filter(date_med >= start)
        if end: q_medical = q_medical.filter(date_med <= end)
        medicals = q_medical.order_by(date_med.desc()).all()

    if report_type in ["all", "meds"]:
        q_meds = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman), joinedload(StockTransaction.user)).filter(StockTransaction.amount < 0)
        if start: q_meds = q_meds.filter(func.date(StockTransaction.created_at) >= start)
        if end: q_meds = q_meds.filter(func.date(StockTransaction.created_at) <= end)
        meds = q_meds.order_by(StockTransaction.created_at.desc()).all()

    units = db.query(Unit).order_by(Unit.name).all()

    return render(
        "reports.html", request,
        current_user=current_user,
        start_date=start_date,
        end_date=end_date,
        report_type=report_type,
        outpatients=outpatients,
        medicals=medicals,
        meds=meds,
        units=units,
    )


@router.get("/reports/export")
async def export_reports_pdf(
    start_date: str = "",
    end_date: str = "",
    report_type: str = "all",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)

    outpatients = []
    medicals = []
    meds = []

    if report_type in ["all", "outpatient"]:
        q_outpatient = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman))
        if start: q_outpatient = q_outpatient.filter(OutpatientRecord.visit_date >= start)
        if end: q_outpatient = q_outpatient.filter(OutpatientRecord.visit_date <= end)
        outpatients = q_outpatient.order_by(OutpatientRecord.visit_date.desc()).all()

    if report_type in ["all", "medical"]:
        q_medical = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman))
        date_med = func.coalesce(MedicalRecord.visit_date, func.date(MedicalRecord.created_at))
        if start: q_medical = q_medical.filter(date_med >= start)
        if end: q_medical = q_medical.filter(date_med <= end)
        medicals = q_medical.order_by(date_med.desc()).all()

    if report_type in ["all", "meds"]:
        q_meds = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman), joinedload(StockTransaction.user)).filter(StockTransaction.amount < 0)
        if start: q_meds = q_meds.filter(func.date(StockTransaction.created_at) >= start)
        if end: q_meds = q_meds.filter(func.date(StockTransaction.created_at) <= end)
        meds = q_meds.order_by(StockTransaction.created_at.desc()).all()

    pdf_buffer = pdf_reports.generate_pdf_report(outpatients, medicals, meds, start_date, end_date, report_type)
    headers = {'Content-Disposition': 'attachment; filename="report.pdf"'}
    return StreamingResponse(pdf_buffer, media_type="application/pdf", headers=headers)


@router.get("/reports/dispense", response_class=HTMLResponse)
async def dispense_report(
    request: Request,
    med_id: str = "",
    start_date: str = "",
    end_date: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    medications = db.query(Medication).order_by(Medication.name).all()

    query = db.query(StockTransaction).options(
        joinedload(StockTransaction.medication),
        joinedload(StockTransaction.serviceman),
        joinedload(StockTransaction.user)
    ).filter(StockTransaction.amount < 0)

    selected_med = None
    if med_id and med_id.isdigit():
        selected_med = int(med_id)
        query = query.filter(StockTransaction.medication_id == selected_med)

    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(func.date(StockTransaction.created_at) >= start)
        except ValueError: pass
    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(func.date(StockTransaction.created_at) <= end)
        except ValueError: pass

    transactions = query.order_by(StockTransaction.created_at.asc()).all()

    return render(
        "reports_dispense.html", request,
        current_user=current_user,
        medications=medications,
        transactions=transactions,
        selected_med=med_id,
        start_date=start_date,
        end_date=end_date
    )


@router.get("/reports/dispense/export")
async def export_dispense_pdf(
    med_id: str = "",
    start_date: str = "",
    end_date: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    medications = db.query(Medication).all()
    med_name = "Все препараты"
    if med_id and med_id.isdigit():
        med = next((m for m in medications if m.id == int(med_id)), None)
        if med: med_name = med.name

    query = db.query(StockTransaction).options(
        joinedload(StockTransaction.medication),
        joinedload(StockTransaction.serviceman),
        joinedload(StockTransaction.user)
    ).filter(StockTransaction.amount < 0)

    if med_id and med_id.isdigit():
        query = query.filter(StockTransaction.medication_id == int(med_id))
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(func.date(StockTransaction.created_at) >= start)
        except ValueError: pass
    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(func.date(StockTransaction.created_at) <= end)
        except ValueError: pass

    transactions = query.order_by(StockTransaction.created_at.asc()).all()
    pdf_buffer = pdf_reports.generate_dispense_pdf(transactions, med_name, start_date, end_date)
    headers = {'Content-Disposition': f'attachment; filename="vedomost_{med_name}.pdf"'}
    return StreamingResponse(pdf_buffer, media_type="application/pdf", headers=headers)


@router.get("/reports/print", response_class=HTMLResponse)
async def reports_print(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    report_type: str = "all",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)

    outpatients, medicals, meds = [], [], []

    if report_type in ["all", "outpatient"]:
        q = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
        if start: q = q.filter(OutpatientRecord.visit_date >= start)
        if end: q = q.filter(OutpatientRecord.visit_date <= end)
        outpatients = q.order_by(OutpatientRecord.visit_date.desc()).all()

    if report_type in ["all", "medical"]:
        q = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
        date_med = func.coalesce(MedicalRecord.visit_date, func.date(MedicalRecord.created_at))
        if start: q = q.filter(date_med >= start)
        if end: q = q.filter(date_med <= end)
        medicals = q.order_by(date_med.desc()).all()

    if report_type in ["all", "meds"]:
        q = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman), joinedload(StockTransaction.user)).filter(StockTransaction.amount < 0)
        if start: q = q.filter(func.date(StockTransaction.created_at) >= start)
        if end: q = q.filter(func.date(StockTransaction.created_at) <= end)
        meds = q.order_by(StockTransaction.created_at.desc()).all()

    if start_date or end_date:
        date_range = f"с {_fmt_date(start_date)} по {_fmt_date(end_date)}"
    else:
        date_range = "за всё время"
    return render("reports_print.html", request, current_user=current_user,
                  outpatients=outpatients, medicals=medicals, meds=meds,
                  report_type=report_type, date_range=date_range)


@router.get("/reports/dispense/print", response_class=HTMLResponse)
async def dispense_print(
    request: Request,
    med_id: str = "",
    start_date: str = "",
    end_date: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    medications = db.query(Medication).all()
    med_name = "Все препараты"
    if med_id and med_id.isdigit():
        med = next((m for m in medications if m.id == int(med_id)), None)
        if med: med_name = med.name

    query = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman)).filter(StockTransaction.amount < 0)
    if med_id and med_id.isdigit(): query = query.filter(StockTransaction.medication_id == int(med_id))
    if start_date:
        try: query = query.filter(func.date(StockTransaction.created_at) >= datetime.strptime(start_date, "%Y-%m-%d").date())
        except ValueError: pass
    if end_date:
        try: query = query.filter(func.date(StockTransaction.created_at) <= datetime.strptime(end_date, "%Y-%m-%d").date())
        except ValueError: pass

    transactions = query.order_by(StockTransaction.created_at.asc()).all()
    if start_date or end_date:
        date_range = f"с {_fmt_date(start_date)} по {_fmt_date(end_date)}"
    else:
        date_range = "за всё время"
    return render("reports_dispense_print.html", request, current_user=current_user,
                  transactions=transactions, med_name=med_name, date_range=date_range)


@router.get("/reports/unit", response_class=HTMLResponse)
async def report_unit_page(
    request: Request,
    unit_id: str = "",
    start_date: str = "",
    end_date: str = "",
    include_children: str = "1",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    units = db.query(Unit).order_by(Unit.name).all()
    start, end = _parse_dates(start_date, end_date)
    include_children_bool = (include_children != "0")

    unit = None
    data = None
    error = None

    if unit_id:
        if unit_id.isdigit():
            unit = db.query(Unit).filter(Unit.id == int(unit_id)).first()
            if unit:
                data = _unit_report_data(db, unit, start, end, include_children_bool)
            else:
                error = "Подразделение не найдено"
        else:
            error = "Некорректный идентификатор подразделения"

    return render(
        "reports_unit.html", request,
        current_user=current_user,
        units=units,
        unit=unit,
        data=data,
        start_date=start_date,
        end_date=end_date,
        include_children=("1" if include_children_bool else "0"),
        error=error,
    )


@router.get("/reports/unit/print", response_class=HTMLResponse)
async def report_unit_print(
    request: Request,
    unit_id: str = "",
    start_date: str = "",
    end_date: str = "",
    include_children: str = "1",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    if not unit_id or not unit_id.isdigit():
        return RedirectResponse(url="/reports/unit", status_code=303)

    unit = db.query(Unit).filter(Unit.id == int(unit_id)).first()
    if not unit:
        return RedirectResponse(url="/reports/unit?error=Подразделение+не+найдено", status_code=303)

    start, end = _parse_dates(start_date, end_date)
    include_children_bool = (include_children != "0")
    data = _unit_report_data(db, unit, start, end, include_children_bool)

    if start_date or end_date:
        period_text = f"с {_fmt_date(start_date)} по {_fmt_date(end_date)}"
    else:
        period_text = "за всё время"

    return render(
        "reports_unit_print.html", request,
        current_user=current_user,
        unit=unit,
        data=data,
        start_date=start_date,
        end_date=end_date,
        include_children=include_children_bool,
        period_text=period_text,
    )