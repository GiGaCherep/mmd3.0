from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, date

from database import get_db
from dependencies import get_current_user_web, require_medical_staff
from models import MedicalRecord, OutpatientRecord, Serviceman, User
from core.templates import render
from utils import audit

router = APIRouter(tags=["Medical"])

@router.get("/medical/new", response_class=HTMLResponse)
async def medical_new_form(request: Request, serviceman_id: int = None, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    selected_sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first() if serviceman_id else None
    
    # Передаем сегодняшнюю дату по умолчанию
    today = date.today().isoformat()
    
    return render("medical_new.html", request, current_user=current_user, servicemen=servicemen, selected_sm=selected_sm, today=today, error=None)

@router.post("/medical/new", response_class=HTMLResponse)
async def medical_new_submit(
    request: Request, serviceman_id: int = Form(...), record_type: str = Form(...),
    visit_date: str = Form(None), # <-- ДОБАВЛЕНО
    diagnosis: str = Form(...), icd_code: str = Form(""), complaints: str = Form(""),
    treatment: str = Form(""), outcome: str = Form(""), triage_color: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return RedirectResponse(url="/medical/new?error=Военнослужащий+не+найден", status_code=303)

    # Парсим дату обращения
    v_date = date.today()
    if visit_date:
        try: v_date = datetime.strptime(visit_date, "%Y-%m-%d").date()
        except ValueError: pass

    is_infectious = (record_type == "infection")

    record = MedicalRecord(
        serviceman_id=serviceman_id, doctor_id=current_user.id,
        record_type=record_type, is_infectious=is_infectious,
        visit_date=v_date, # <-- СОХРАНЯЕМ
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
async def journal_admission(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    records = (db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
               .filter(MedicalRecord.record_type == "admission").order_by(MedicalRecord.created_at.desc()).all())
    return render("journal_admission.html", request, current_user=current_user, records=records)

@router.get("/medical/journals/infection", response_class=HTMLResponse)
async def journal_infection(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    records = (db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
               .filter(MedicalRecord.is_infectious.is_(True)).order_by(MedicalRecord.created_at.desc()).all())
    return render("journal_infection.html", request, current_user=current_user, records=records)

@router.get("/medical/journals/outside", response_class=HTMLResponse)
async def journal_outside(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    records = (db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
               .filter(MedicalRecord.record_type == "outside").order_by(MedicalRecord.created_at.desc()).all())
    return render("journal_outside.html", request, current_user=current_user, records=records)

@router.get("/medical/journals/outpatient", response_class=HTMLResponse)
async def journal_outpatient(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    records = (db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
               .order_by(OutpatientRecord.visit_date.desc(), OutpatientRecord.id.desc()).all())
    return render("journal_outpatient.html", request, current_user=current_user, records=records, message=request.query_params.get("message"))

@router.get("/medical/journals/outpatient/new", response_class=HTMLResponse)
async def outpatient_new_form(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=None, today=date.today().isoformat(), error=None)

@router.post("/medical/journals/outpatient/new", response_class=HTMLResponse)
async def outpatient_new_submit(
    request: Request, serviceman_id: int = Form(...), visit_date: str = Form(...),
    diagnosis: str = Form(...), icd_code: str = Form(""), complaints: str = Form(""),
    treatment: str = Form(""), outcome: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    try:
        v_date = datetime.strptime(visit_date, "%Y-%m-%d").date()
    except ValueError:
        return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=None, today=visit_date, error="Неверный формат даты")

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
    return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=record, today=record.visit_date.isoformat(), error=None)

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
        return render("outpatient_form.html", request, current_user=current_user, servicemen=servicemen, record=record, today=visit_date, error="Неверный формат даты")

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

# --- ПЕЧАТНЫЕ ФОРМЫ ---
@router.get("/medical/journals/{journal_type}/print", response_class=HTMLResponse)
async def journal_print(journal_type: str, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    if journal_type == "admission":
        title = "Журнал учёта приёма"
        records = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "admission").order_by(MedicalRecord.created_at.desc()).all()
    elif journal_type == "infection":
        title = "Журнал инфекционных больных"
        records = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.is_infectious.is_(True)).order_by(MedicalRecord.created_at.desc()).all()
    elif journal_type == "outside":
        title = "Журнал помощи вне МП"
        records = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor)).filter(MedicalRecord.record_type == "outside").order_by(MedicalRecord.created_at.desc()).all()
    elif journal_type == "outpatient":
        title = "Журнал амбулаторных больных"
        records = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor)).order_by(OutpatientRecord.visit_date.desc()).all()
    else:
        return RedirectResponse(url="/medical/journals?error=Неизвестный+журнал", status_code=303)

    return render("journal_print.html", request, current_user=current_user, records=records, title=title, journal_type=journal_type)