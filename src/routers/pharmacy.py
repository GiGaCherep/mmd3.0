from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from datetime import datetime

from database import get_db
from dependencies import get_current_user_web, require_admin, require_medical_staff
from models import Medication, MedicationCategory, StorageLocation, StockTransaction, User, Prescription
from core.templates import render
from utils import audit
import pharma_service

router = APIRouter(tags=["Pharmacy"])


@router.get("/pharmacy", response_class=HTMLResponse)
async def pharmacy_index(request: Request, q: str = "", category_id: str = "", sort_by: str = "name", db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    medications = []
    ai_result = None
    categories = db.query(MedicationCategory).order_by(MedicationCategory.name).all()
    total_meds = db.query(Medication).count()

    query = db.query(Medication)

    selected_category = None
    if category_id and category_id.isdigit():
        selected_category = int(category_id)
        query = query.filter(Medication.category_id == selected_category)

    if q:
        search = f"%{q}%"
        query = query.filter(or_(Medication.name.ilike(search), Medication.description.ilike(search), Medication.indications.ilike(search)))
        if not query.first() and not selected_category:
            ai_result = pharma_service.search_disease_info(q)

    if sort_by == "category":
        medications = query.outerjoin(MedicationCategory).order_by(MedicationCategory.name, Medication.name).all()
    elif sort_by == "location":
        medications = query.outerjoin(StorageLocation).order_by(StorageLocation.name, Medication.name).all()
    else:
        medications = query.order_by(Medication.name).all()

    return render("pharmacy/index.html", request, current_user=current_user, medications=medications, q=q, ai_result=ai_result, categories=categories, selected_category=selected_category, sort_by=sort_by, total_meds=total_meds, message=request.query_params.get("message"), error=request.query_params.get("error"))


@router.get("/pharmacy/replenishment", response_class=HTMLResponse)
async def pharmacy_replenishment(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    categories = db.query(MedicationCategory).order_by(MedicationCategory.name).all()
    report_data = []

    for cat in categories:
        critical_meds = [m for m in cat.medications if (m.current_stock or 0) <= (m.min_stock or 10)]
        if critical_meds:
            report_data.append({"name": cat.name, "meds": critical_meds})

    unclassified = db.query(Medication).filter(Medication.category_id.is_(None)).all()
    unclassified_critical = [m for m in unclassified if (m.current_stock or 0) <= (m.min_stock or 10)]
    if unclassified_critical:
        report_data.append({"name": "Без группы", "meds": unclassified_critical})

    return render("pharmacy/replenishment.html", request, current_user=current_user, report_data=report_data)


@router.get("/pharmacy/ai-search", response_class=HTMLResponse)
async def pharmacy_ai_search_form(request: Request, current_user: User = Depends(get_current_user_web)):
    return render("pharmacy/ai_search.html", request, current_user=current_user, result=None, symptoms="")


@router.post("/pharmacy/ai-search", response_class=HTMLResponse)
async def pharmacy_ai_search_submit(request: Request, symptoms: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    result = pharma_service.search_disease_info(symptoms)
    for med_info in result["medications"]:
        stock_med = db.query(Medication).filter(Medication.name.ilike(f"%{med_info['name']}%")).first()
        med_info["in_stock"] = stock_med.current_stock if stock_med else 0
        med_info["stock_id"] = stock_med.id if stock_med else None
    return render("pharmacy/ai_search.html", request, current_user=current_user, result=result, symptoms=symptoms)


@router.get("/pharmacy/settings", response_class=HTMLResponse)
async def pharmacy_settings(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    categories = db.query(MedicationCategory).order_by(MedicationCategory.name).all()
    locations = db.query(StorageLocation).order_by(StorageLocation.name).all()
    return render("pharmacy/settings.html", request, current_user=current_user, categories=categories, locations=locations)


@router.post("/pharmacy/settings/category")
async def add_category(name: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    if not db.query(MedicationCategory).filter(MedicationCategory.name == name).first():
        db.add(MedicationCategory(name=name))
        db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Группа+добавлена", status_code=303)


@router.post("/pharmacy/settings/location")
async def add_location(name: str = Form(...), description: str = Form(""), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    if not db.query(StorageLocation).filter(StorageLocation.name == name).first():
        db.add(StorageLocation(name=name, description=description or None))
        db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Место+добавлено", status_code=303)


@router.get("/pharmacy/settings/category/{cat_id}/edit", response_class=HTMLResponse)
async def edit_category_form(cat_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    cat = db.query(MedicationCategory).filter(MedicationCategory.id == cat_id).first()
    if not cat:
        return RedirectResponse(url="/pharmacy/settings?error=Группа+не+найдена", status_code=303)
    return render("pharmacy/category_edit.html", request, current_user=current_user, cat=cat, error=None)


@router.post("/pharmacy/settings/category/{cat_id}/edit")
async def edit_category_submit(cat_id: int, request: Request, name: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    cat = db.query(MedicationCategory).filter(MedicationCategory.id == cat_id).first()
    if not cat:
        return RedirectResponse(url="/pharmacy/settings?error=Группа+не+найдена", status_code=303)
    if db.query(MedicationCategory).filter(MedicationCategory.name == name, MedicationCategory.id != cat_id).first():
        return render("pharmacy/category_edit.html", request, current_user=current_user, cat=cat, error="Группа с таким названием уже существует")
    cat.name = name
    db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Группа+обновлена", status_code=303)


@router.post("/pharmacy/settings/category/{cat_id}/delete")
async def delete_category(cat_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    cat = db.query(MedicationCategory).filter(MedicationCategory.id == cat_id).first()
    if not cat:
        return RedirectResponse(url="/pharmacy/settings?error=Группа+не+найдена", status_code=303)
    if cat.medications:
        return RedirectResponse(url="/pharmacy/settings?error=Нельзя+удалить+группу,+к+ней+привязаны+препараты", status_code=303)
    db.delete(cat)
    db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Группа+удалена", status_code=303)


@router.get("/pharmacy/settings/location/{loc_id}/edit", response_class=HTMLResponse)
async def edit_location_form(loc_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    loc = db.query(StorageLocation).filter(StorageLocation.id == loc_id).first()
    if not loc:
        return RedirectResponse(url="/pharmacy/settings?error=Место+не+найдено", status_code=303)
    return render("pharmacy/location_edit.html", request, current_user=current_user, loc=loc, error=None)


@router.post("/pharmacy/settings/location/{loc_id}/edit")
async def edit_location_submit(loc_id: int, request: Request, name: str = Form(...), description: str = Form(""), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    loc = db.query(StorageLocation).filter(StorageLocation.id == loc_id).first()
    if not loc:
        return RedirectResponse(url="/pharmacy/settings?error=Место+не+найдено", status_code=303)
    if db.query(StorageLocation).filter(StorageLocation.name == name, StorageLocation.id != loc_id).first():
        return render("pharmacy/location_edit.html", request, current_user=current_user, loc=loc, error="Место с таким названием уже существует")
    loc.name = name
    loc.description = description or None
    db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Место+обновлено", status_code=303)


@router.post("/pharmacy/settings/location/{loc_id}/delete")
async def delete_location(loc_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    loc = db.query(StorageLocation).filter(StorageLocation.id == loc_id).first()
    if not loc:
        return RedirectResponse(url="/pharmacy/settings?error=Место+не+найдено", status_code=303)
    if loc.medications:
        return RedirectResponse(url="/pharmacy/settings?error=Нельзя+удалить+место,+к+нему+привязаны+препараты", status_code=303)
    db.delete(loc)
    db.commit()
    return RedirectResponse(url="/pharmacy/settings?message=Место+удалено", status_code=303)


@router.get("/pharmacy/new", response_class=HTMLResponse)
async def pharmacy_new(request: Request, prefill_name: str = "", db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    categories = db.query(MedicationCategory).order_by(MedicationCategory.name).all()
    locations = db.query(StorageLocation).order_by(StorageLocation.name).all()
    return render("pharmacy/form.html", request, current_user=current_user, medication=None, prefill_name=prefill_name, categories=categories, locations=locations, error=None)


@router.post("/pharmacy/new")
async def pharmacy_new_submit(
    request: Request, name: str = Form(...), form: str = Form(""), dosage: str = Form(""),
    description: str = Form(""), current_stock: int = Form(0), min_stock: int = Form(10),
    category_id: str = Form(""), location_id: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    if current_stock < 0 or min_stock < 0:
        return RedirectResponse(url="/pharmacy/new?error=Остатки+не+могут+быть+отрицательными", status_code=303)

    category_id_int = int(category_id) if category_id and category_id.isdigit() else None
    location_id_int = int(location_id) if location_id and location_id.isdigit() else None

    info = {"indications": "", "contraindications": "", "interactions": "", "side_effects": ""}

    med = Medication(
        name=name, form=form, dosage=dosage, description=description,
        category_id=category_id_int, location_id=location_id_int,
        indications=info["indications"], contraindications=info["contraindications"],
        interactions=info["interactions"], side_effects=info["side_effects"],
        current_stock=current_stock, min_stock=min_stock
    )
    db.add(med)
    db.flush()

    if current_stock > 0:
        db.add(StockTransaction(medication_id=med.id, user_id=current_user.id, amount=current_stock, reason="Первичное поступление"))

    audit(db, current_user, "medication.create", "medication", med.id, {"name": name})
    db.commit()
    return RedirectResponse(url="/pharmacy?message=Лекарство+добавлено", status_code=303)


@router.get("/pharmacy/{med_id}/edit", response_class=HTMLResponse)
async def pharmacy_edit_form(med_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Препарат+не+найден", status_code=303)

    categories = db.query(MedicationCategory).order_by(MedicationCategory.name).all()
    locations = db.query(StorageLocation).order_by(StorageLocation.name).all()

    return render("pharmacy/edit.html", request, current_user=current_user, med=med, categories=categories, locations=locations, error=request.query_params.get("error"))


@router.post("/pharmacy/{med_id}/edit", response_class=HTMLResponse)
async def pharmacy_edit_submit(
    med_id: int, request: Request, name: str = Form(...), form: str = Form(""), dosage: str = Form(""),
    description: str = Form(""), indications: str = Form(""), contraindications: str = Form(""),
    interactions: str = Form(""), side_effects: str = Form(""), min_stock: int = Form(10),
    category_id: str = Form(""), location_id: str = Form(""),
    db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)
):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Препарат+не+найден", status_code=303)

    if min_stock < 0:
        return RedirectResponse(url=f"/pharmacy/{med_id}/edit?error=Минимальный+запас+не+может+быть+отрицательным", status_code=303)

    category_id_int = int(category_id) if category_id and category_id.isdigit() else None
    location_id_int = int(location_id) if location_id and location_id.isdigit() else None

    med.name = name
    med.form = form or None
    med.dosage = dosage or None
    med.description = description or None
    med.indications = indications or None
    med.contraindications = contraindications or None
    med.interactions = interactions or None
    med.side_effects = side_effects or None
    med.min_stock = min_stock
    med.category_id = category_id_int
    med.location_id = location_id_int

    audit(db, current_user, "medication.edit", "medication", med.id, {"name": name})
    db.commit()

    return RedirectResponse(url=f"/pharmacy/{med_id}?message=Данные+препарата+обновлены", status_code=303)


@router.post("/pharmacy/{med_id}/stock")
async def pharmacy_stock_update(med_id: int, amount: int = Form(...), reason: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Не+найдено", status_code=303)

    if amount < 0 and abs(amount) > med.current_stock:
        return RedirectResponse(url="/pharmacy?error=Недостаточно+на+складе", status_code=303)

    med.current_stock += amount
    db.add(StockTransaction(medication_id=med.id, user_id=current_user.id, amount=amount, reason=reason))
    audit(db, current_user, "medication.stock_update", "medication", med.id,
          {"amount": amount, "reason": reason, "new_stock": med.current_stock})
    db.commit()
    return RedirectResponse(url="/pharmacy?message=Склад+обновлен", status_code=303)


@router.post("/pharmacy/{med_id}/sync")
async def pharmacy_medication_sync(med_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Препарат+не+найден", status_code=303)

    info = pharma_service.search_drug_info(med.name)

    med.indications = info["indications"]
    med.contraindications = info["contraindications"]
    med.interactions = info["interactions"]
    med.side_effects = info["side_effects"]
    med.last_synced_at = datetime.utcnow()

    audit(db, current_user, "medication.sync", "medication", med.id, {"name": med.name})
    db.commit()

    return RedirectResponse(url=f"/pharmacy/{med_id}?message=Информация+обновлена+из+интернета", status_code=303)


@router.post("/pharmacy/{med_id}/delete")
async def pharmacy_medication_delete(med_id: int, confirm_name: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Препарат+не+найден", status_code=303)

    if confirm_name.strip().lower() != med.name.lower():
        return RedirectResponse(url=f"/pharmacy/{med_id}/edit?error=Введённое+название+не+совпадает", status_code=303)

    if db.query(Prescription).filter(Prescription.medication_id == med_id).first():
        return RedirectResponse(url="/pharmacy?error=Нельзя+удалить+препарат,+он+есть+в+назначениях", status_code=303)

    name = med.name
    db.query(StockTransaction).filter(StockTransaction.medication_id == med_id).delete()
    db.delete(med)
    audit(db, current_user, "medication.delete", "medication", med_id, {"name": name})
    db.commit()

    return RedirectResponse(url="/pharmacy?message=Препарат+удален+из+реестра", status_code=303)


@router.get("/pharmacy/{med_id}", response_class=HTMLResponse)
async def pharmacy_medication_detail(med_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    med = db.query(Medication).filter(Medication.id == med_id).first()
    if not med:
        return RedirectResponse(url="/pharmacy?error=Препарат+не+найден", status_code=303)

    transactions = (db.query(StockTransaction).options(joinedload(StockTransaction.user), joinedload(StockTransaction.serviceman))
                    .filter(StockTransaction.medication_id == med_id).order_by(StockTransaction.created_at.desc()).limit(20).all())

    return render("pharmacy/detail.html", request, current_user=current_user, med=med, transactions=transactions, message=request.query_params.get("message"), error=request.query_params.get("error"))