from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from datetime import datetime, date

from database import get_db
from dependencies import get_current_user_web, require_medical_staff
from models import MedicalRecord, OutpatientRecord, Serviceman, Unit, User
from core.templates import render
from utils import audit

router = APIRouter(tags=["Medical"])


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


def _fmt_date(val) -> str:
    if not val:
        return "..."
    try:
        if isinstance(val, str):
            return datetime.strptime(val, "%Y-%m-%d").strftime("%d.%m.%Y")
        if isinstance(val, date):
            return val.strftime("%d.%m.%Y")
        return val.date().strftime("%d.%m.%Y")
    except Exception:
        return str(val)


def _apply_medical_filters(query, start, end, sort):
    date_expr = func.coalesce(MedicalRecord.visit_date, func.date(MedicalRecord.created_at))
    if start:
        query = query.filter(date_expr >= start)
    if end:
        query = query.filter(date_expr <= end)

    if sort in ("asc", "date_asc"):
        query = query.order_by(date_expr.asc(), MedicalRecord.id.asc())
    elif sort == "unit_asc":
        query = query.join(Serviceman, MedicalRecord.serviceman_id == Serviceman.id)
        query = query.order_by(Serviceman.unit.asc(), date_expr.desc(), MedicalRecord.id.desc())
    elif sort == "unit_desc":
        query = query.join(Serviceman, MedicalRecord.serviceman_id == Serviceman.id)
        query = query.order_by(Serviceman.unit.desc(), date_expr.desc(), MedicalRecord.id.desc())
    else:
        query = query.order_by(date_expr.desc(), MedicalRecord.id.desc())
    return query


def _apply_outpatient_filters(query, start, end, sort):
    if start:
        query = query.filter(OutpatientRecord.visit_date >= start)
    if end:
        query = query.filter(OutpatientRecord.visit_date <= end)

    if sort in ("asc", "date_asc"):
        query = query.order_by(OutpatientRecord.visit_date.asc(), OutpatientRecord.id.asc())
    elif sort == "unit_asc":
        query = query.join(Serviceman, OutpatientRecord.serviceman_id == Serviceman.id)
        query = query.order_by(Serviceman.unit.asc(), OutpatientRecord.visit_date.desc(), OutpatientRecord.id.desc())
    elif sort == "unit_desc":
        query = query.join(Serviceman, OutpatientRecord.serviceman_id == Serviceman.id)
        query = query.order_by(Serviceman.unit.desc(), OutpatientRecord.visit_date.desc(), OutpatientRecord.id.desc())
    else:
        query = query.order_by(OutpatientRecord.visit_date.desc(), OutpatientRecord.id.desc())
    return query


@router.get("/medical/new", response_class=HTMLResponse)
async def medical_new_form(request: Request, serviceman_id: int = None,
                          db: Session = Depends(get_db),
                          current_user: User = Depends(require_medical_staff)):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    units = db.query(Unit).order_by(Unit.name).all()
    selected_sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first() if serviceman_id else None
    today = date.today().isoformat()
    return render("medical_new.html", request, current_user=current_user,
                  servicemen=servicemen, selected_sm=selected_sm,
                  units=units, today=today, error=None)

@router.post("/medical/new", response_class=HTMLResponse)
async def medical_new_submit(
    request: Request, serviceman_id: int = Form(...), record_type: str = Form(...),
    visit_date: str = Form(None),
    diagnosis: str = Form(...), icd_code: str = Form(""), complaints: str = Form(""),
    treatment: str = Form(""), outcome: str = Form(""), triage_color: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return render("medical_new.html", request, current_user=current_user, servicemen=servicemen,
                      selected_sm=None, today=date.today().isoformat(),
                      error="Военнослужащий не найден")

    try:
        v_date = datetime.strptime(visit_date, "%Y-%m-%d").date() if visit_date else date.today()
    except ValueError:
        return render("medical_new.html", request, current_user=current_user, servicemen=servicemen,
                      selected_sm=sm, today=visit_date or date.today().isoformat(),
                      error="Неверный формат даты")

    is_infectious = (record_type == "infection")

    record = MedicalRecord(
        serviceman_id=serviceman_id, doctor_id=current_user.id,
        record_type=record_type, is_infectious=is_infectious,
        visit_date=v_date,
        diagnosis=diagnosis, icd_code=icd_code or None,
        complaints=complaints or None, treatment=treatment or None,
        outcome=outcome or None, triage_color=triage_color or None,
    )
    db.add(record)
    db.flush()
    audit(db, current_user, "medical_record.create", "medical_record", record.id, {"diagnosis": diagnosis})
    db.commit()
    return RedirectResponse(url="/medical/journals?message=Запись+добавлена", status_code=303)


@router.get("/medical/journals", response_class=HTMLResponse)
async def journals_index(request: Request, current_user: User = Depends(get_current_user_web)):
    return render("journals_index.html", request, current_user=current_user)


@router.get("/medical/journals/admission", response_class=HTMLResponse)
async def journal_admission(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    sort: str = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)
    query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "admission")
    query = _apply_medical_filters(query, start, end, sort)
    records = query.all()
    return render("journal_admission.html", request, current_user=current_user, records=records,
                  start_date=start_date, end_date=end_date, sort=sort)


@router.get("/medical/journals/infection", response_class=HTMLResponse)
async def journal_infection(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    sort: str = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)
    query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.is_infectious.is_(True))
    query = _apply_medical_filters(query, start, end, sort)
    records = query.all()
    return render("journal_infection.html", request, current_user=current_user, records=records,
                  start_date=start_date, end_date=end_date, sort=sort)


@router.get("/medical/journals/outside", response_class=HTMLResponse)
async def journal_outside(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    sort: str = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)
    query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "outside")
    query = _apply_medical_filters(query, start, end, sort)
    records = query.all()
    return render("journal_outside.html", request, current_user=current_user, records=records,
                  start_date=start_date, end_date=end_date, sort=sort)


@router.get("/medical/journals/outpatient", response_class=HTMLResponse)
async def journal_outpatient(
    request: Request,
    start_date: str = "",
    end_date: str = "",
    sort: str = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)
    query = (
        db.query(OutpatientRecord)
        .options(
            joinedload(OutpatientRecord.serviceman),
            joinedload(OutpatientRecord.doctor),
            joinedload(OutpatientRecord.treatment_record),
        )
    )
    query = _apply_outpatient_filters(query, start, end, sort)
    records = query.all()
    return render("journal_outpatient.html", request, current_user=current_user, records=records,
                  start_date=start_date, end_date=end_date, sort=sort,
                  message=request.query_params.get("message"))


@router.get("/medical/journals/outpatient/new", response_class=HTMLResponse)
async def outpatient_new_form(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=None,
                  today=date.today().isoformat(), error=None)


@router.post("/medical/journals/outpatient/new", response_class=HTMLResponse)
async def outpatient_new_submit(
    request: Request, serviceman_id: int = Form(...), visit_date: str = Form(...),
    diagnosis: str = Form(...), icd_code: str = Form(""), complaints: str = Form(""),
    treatment: str = Form(""), outcome: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()

    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen,
                      record=None, today=visit_date, error="Военнослужащий не найден")

    try:
        v_date = datetime.strptime(visit_date, "%Y-%m-%d").date()
    except ValueError:
        return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=None,
                      today=visit_date, error="Неверный формат даты")

    record = OutpatientRecord(
        serviceman_id=serviceman_id, doctor_id=current_user.id, visit_date=v_date,
        diagnosis=diagnosis, icd_code=icd_code or None, complaints=complaints or None,
        treatment=treatment or None, outcome=outcome or None,
    )
    db.add(record)
    db.flush()
    audit(db, current_user, "outpatient.create", "outpatient", record.id, {"diagnosis": diagnosis})
    db.commit()
    return RedirectResponse(url="/medical/journals/outpatient?message=Запись+добавлена", status_code=303)


@router.get("/medical/journals/outpatient/{record_id}/edit", response_class=HTMLResponse)
async def outpatient_edit_form(record_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    record = db.query(OutpatientRecord).filter(OutpatientRecord.id == record_id).first()
    if not record:
        return RedirectResponse(url="/medical/journals/outpatient?error=Запись+не+найдена", status_code=303)
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=record,
                  today=record.visit_date.isoformat(), error=None)


@router.post("/medical/journals/outpatient/{record_id}/edit", response_class=HTMLResponse)
async def outpatient_edit_submit(
    record_id: int, request: Request, serviceman_id: int = Form(...), visit_date: str = Form(...),
    diagnosis: str = Form(...), icd_code: str = Form(""), complaints: str = Form(""),
    treatment: str = Form(""), outcome: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    record = db.query(OutpatientRecord).filter(OutpatientRecord.id == record_id).first()
    if not record:
        return RedirectResponse(url="/medical/journals/outpatient?error=Запись+не+найдена", status_code=303)

    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    try:
        v_date = datetime.strptime(visit_date, "%Y-%m-%d").date()
    except ValueError:
        return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=record,
                      today=visit_date, error="Неверный формат даты")

    record.serviceman_id = serviceman_id
    record.visit_date = v_date
    record.diagnosis = diagnosis
    record.icd_code = icd_code or None
    record.complaints = complaints or None
    record.treatment = treatment or None
    record.outcome = outcome or None

    audit(db, current_user, "outpatient.edit", "outpatient", record.id, {"diagnosis": diagnosis})
    db.commit()
    return RedirectResponse(url="/medical/journals/outpatient?message=Запись+обновлена", status_code=303)


@router.get("/medical/journals/{journal_type}/print", response_class=HTMLResponse)
async def journal_print(
    journal_type: str, request: Request,
    start_date: str = "",
    end_date: str = "",
    sort: str = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    start, end = _parse_dates(start_date, end_date)

    period_text = ""
    if start_date or end_date:
        period_text = f"Период: с {_fmt_date(start_date)} по {_fmt_date(end_date)}"

    if journal_type == "admission":
        title = "Журнал учёта приёма"
        query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "admission")
        query = _apply_medical_filters(query, start, end, sort)
        records = query.all()
    elif journal_type == "infection":
        title = "Журнал инфекционных больных"
        query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.is_infectious.is_(True))
        query = _apply_medical_filters(query, start, end, sort)
        records = query.all()
    elif journal_type == "outside":
        title = "Журнал помощи вне МП"
        query = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "outside")
        query = _apply_medical_filters(query, start, end, sort)
        records = query.all()
    elif journal_type == "outpatient":
        title = "Журнал амбулаторных больных"
        query = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
        query = _apply_outpatient_filters(query, start, end, sort)
        records = query.all()
    else:
        return RedirectResponse(url="/medical/journals?error=Неизвестный+журнал", status_code=303)

    return render("journal_print.html", request, current_user=current_user, records=records,
                  title=title, journal_type=journal_type, period_text=period_text)