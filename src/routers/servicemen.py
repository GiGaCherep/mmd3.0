from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_

from database import get_db
from dependencies import get_current_user_web, require_medical_staff
from models import Serviceman, Document, MedicalRecord, Medication, StockTransaction, User, Unit
from core.config import STATUS_LABELS
from core.templates import render
from utils import audit, can_view_classification

router = APIRouter(tags=["Servicemen"])


@router.get("/servicemen", response_class=HTMLResponse)
async def servicemen_list(request: Request, q: str = "", db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    query = db.query(Serviceman).options(joinedload(Serviceman.unit_obj)).filter(Serviceman.is_active.is_(True))
    if q:
        search = f"%{q}%"
        query = query.filter(
            or_(
                Serviceman.full_name.ilike(search),
                Serviceman.service_number.ilike(search),
                Serviceman.unit.ilike(search),
                Serviceman.callsign.ilike(search)
            )
        )
    servicemen = query.order_by(Serviceman.full_name).all()
    return render("servicemen.html", request, current_user=current_user, servicemen=servicemen, q=q)


@router.get("/servicemen/new", response_class=HTMLResponse)
async def serviceman_new_form(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    units = db.query(Unit).order_by(Unit.name).all()
    return render("serviceman_new.html", request, current_user=current_user, units=units, error=None)


@router.post("/servicemen/new", response_class=HTMLResponse)
async def serviceman_new_submit(
    request: Request, full_name: str = Form(...), rank: str = Form(...), service_number: str = Form(""),
    callsign: str = Form(""), unit_id: str = Form(""), military_unit: str = Form(...), blood_type: str = Form(""), allergies: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)
):
    units = db.query(Unit).order_by(Unit.name).all()

    if service_number and db.query(Serviceman).filter(Serviceman.service_number == service_number).first():
        return render("serviceman_new.html", request, current_user=current_user, units=units, error="Номер жетона уже существует")

    unit_id_int = int(unit_id) if unit_id and unit_id.isdigit() else None
    if unit_id and unit_id_int is None:
        return render("serviceman_new.html", request, current_user=current_user, units=units, error="Некорректное подразделение")

    selected_unit = db.query(Unit).filter(Unit.id == unit_id_int).first() if unit_id_int else None

    sm = Serviceman(
        full_name=full_name, rank=rank,
        service_number=service_number or None,
        callsign=callsign or None,
        unit_id=selected_unit.id if selected_unit else None,
        unit=selected_unit.name if selected_unit else "Не указано",
        military_unit=military_unit,
        blood_type=blood_type or None, allergies=allergies or None
    )
    db.add(sm)
    db.flush()
    audit(db, current_user, "serviceman.create", "serviceman", sm.id, {"name": full_name})
    db.commit()
    return RedirectResponse(url="/servicemen?message=Военнослужащий+добавлен", status_code=303)


@router.get("/servicemen/{serviceman_id}/edit", response_class=HTMLResponse)
async def serviceman_edit_form(serviceman_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return RedirectResponse(url="/servicemen?error=Военнослужащий+не+найден", status_code=303)
    units = db.query(Unit).order_by(Unit.name).all()
    return render("serviceman_edit.html", request, current_user=current_user, sm=sm, units=units, error=None)


@router.post("/servicemen/{serviceman_id}/edit", response_class=HTMLResponse)
async def serviceman_edit_submit(
    serviceman_id: int, request: Request, full_name: str = Form(...), rank: str = Form(...),
    service_number: str = Form(""), callsign: str = Form(""), unit_id: str = Form(""),
    military_unit: str = Form(...), blood_type: str = Form(""), allergies: str = Form(""),
    is_active: str | None = Form(None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)
):
    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return RedirectResponse(url="/servicemen?error=Военнослужащий+не+найден", status_code=303)

    units = db.query(Unit).order_by(Unit.name).all()

    if service_number:
        existing = db.query(Serviceman).filter(Serviceman.service_number == service_number, Serviceman.id != serviceman_id).first()
        if existing:
            return render("serviceman_edit.html", request, current_user=current_user, sm=sm, units=units,
                          error="Номер жетона уже занят другим военнослужащим")

    unit_id_int = int(unit_id) if unit_id and unit_id.isdigit() else None
    if unit_id and unit_id_int is None:
        return render("serviceman_edit.html", request, current_user=current_user, sm=sm, units=units,
                      error="Некорректное подразделение")

    selected_unit = db.query(Unit).filter(Unit.id == unit_id_int).first() if unit_id_int else None

    sm.full_name = full_name
    sm.rank = rank
    sm.service_number = service_number or None
    sm.callsign = callsign or None
    sm.unit_id = selected_unit.id if selected_unit else None
    sm.unit = selected_unit.name if selected_unit else "Не указано"
    sm.military_unit = military_unit
    sm.blood_type = blood_type or None
    sm.allergies = allergies or None
    sm.is_active = bool(is_active)

    audit(db, current_user, "serviceman.edit", "serviceman", sm.id, {"name": full_name})
    db.commit()

    return RedirectResponse(url=f"/servicemen/{serviceman_id}?message=Данные+пациента+обновлены", status_code=303)


@router.get("/servicemen/{serviceman_id}", response_class=HTMLResponse)
async def serviceman_detail(serviceman_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    sm = (
        db.query(Serviceman)
        .options(
            joinedload(Serviceman.unit_obj),
            joinedload(Serviceman.documents).joinedload(Document.author),
            joinedload(Serviceman.medical_records).joinedload(MedicalRecord.doctor),
            joinedload(Serviceman.stock_transactions).joinedload(StockTransaction.medication),
            joinedload(Serviceman.stock_transactions).joinedload(StockTransaction.user),
        )
        .filter(Serviceman.id == serviceman_id).first()
    )

    if not sm:
        return RedirectResponse(url="/servicemen?error=Военнослужащий+не+найден", status_code=303)

    accessible_docs = [doc for doc in sm.documents if can_view_classification(current_user, doc.classification)]
    accessible_docs.sort(key=lambda x: x.created_at, reverse=True)
    medical_records = sorted(sm.medical_records, key=lambda x: x.created_at, reverse=True)

    triage_labels = {
        "red": ("Неотложная помощь", "badge-danger"),
        "black": ("Инфекция / Изоляция", "badge-dark"),
        "yellow": ("Сан. обработка", "badge-warning"),
        "blue": ("Радиационное поражение", "badge-primary"),
    }

    medications = db.query(Medication).filter(Medication.current_stock > 0).order_by(Medication.name).all()
    dispensed_meds = [t for t in sm.stock_transactions if t.amount < 0]

    return render(
        "serviceman_detail.html", request,
        current_user=current_user, sm=sm, documents=accessible_docs,
        medical_records=medical_records, dispensed_meds=dispensed_meds,
        medications=medications, status_labels=STATUS_LABELS,
        triage_labels=triage_labels,
        error=request.query_params.get("error"), message=request.query_params.get("message"),
    )


@router.post("/servicemen/{serviceman_id}/dispense")
async def serviceman_dispense_medication(
    serviceman_id: int, medication_id: int = Form(...), amount: int = Form(...),
    reason: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first()
    med = db.query(Medication).filter(Medication.id == medication_id).first()

    if not sm or not med:
        return RedirectResponse(url=f"/servicemen/{serviceman_id}?error=Пациент+или+препарат+не+найден", status_code=303)

    if amount <= 0:
        return RedirectResponse(url=f"/servicemen/{serviceman_id}?error=Количество+должно+быть+больше+0", status_code=303)

    if med.current_stock < amount:
        return RedirectResponse(url=f"/servicemen/{serviceman_id}?error=Недостаточно+препарата+на+складе+(остаток:+{med.current_stock})", status_code=303)

    med.current_stock -= amount

    txn = StockTransaction(
        medication_id=med.id, user_id=current_user.id, serviceman_id=sm.id,
        amount=-amount, reason=f"Назначение: {reason}"
    )
    db.add(txn)
    audit(db, current_user, "medication.dispense", "medication", med.id, {"serviceman": sm.full_name, "amount": amount})
    db.commit()

    return RedirectResponse(url=f"/servicemen/{serviceman_id}?message=Лекарство+успешно+списано", status_code=303)


@router.get("/servicemen/{serviceman_id}/print", response_class=HTMLResponse)
async def serviceman_print(serviceman_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    sm = db.query(Serviceman).options(
        joinedload(Serviceman.unit_obj),
        joinedload(Serviceman.medical_records).joinedload(MedicalRecord.doctor),
        joinedload(Serviceman.stock_transactions).joinedload(StockTransaction.medication),
        joinedload(Serviceman.stock_transactions).joinedload(StockTransaction.user),
    ).filter(Serviceman.id == serviceman_id).first()
    if not sm:
        return RedirectResponse(url="/servicemen?error=Не+найден", status_code=303)

    return render("serviceman_print.html", request, current_user=current_user, sm=sm)