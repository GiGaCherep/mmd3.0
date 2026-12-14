from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
import json
from datetime import date, datetime

from database import get_db
from dependencies import get_current_user_web, require_medical_staff
from models import User, Serviceman, TreatmentRecord, Prescription, Medication, OutpatientRecord
from core.templates import render
from services import cdss_service
from utils import audit

router = APIRouter(tags=["CDSS"])

@router.get("/cdss", response_class=HTMLResponse)
async def cdss_start(request: Request, serviceman_id: int = None, db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    servicemen = db.query(Serviceman).filter(Serviceman.is_active.is_(True)).order_by(Serviceman.full_name).all()
    selected_sm = db.query(Serviceman).filter(Serviceman.id == serviceman_id).first() if serviceman_id else None
    return render("cdss/input.html", request, current_user=current_user, servicemen=servicemen, selected_sm=selected_sm)

@router.post("/cdss/diagnoses", response_class=HTMLResponse)
async def cdss_diagnoses(request: Request, symptoms: str = Form(...), serviceman_id: str = Form(""), current_user: User = Depends(require_medical_staff)):
    diagnoses = cdss_service.search_diagnoses(symptoms)
    return render("cdss/diagnoses.html", request, current_user=current_user, symptoms=symptoms, diagnoses=diagnoses, serviceman_id=serviceman_id)

@router.post("/cdss/medications", response_class=HTMLResponse)
async def cdss_medications(request: Request, diagnoses: list[str] = Form(...), serviceman_id: str = Form(""), db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    meds_by_diag = {diag: cdss_service.search_medications_for_diagnosis(diag, db) for diag in diagnoses}
    
    sm = None
    if serviceman_id:
        sm = db.query(Serviceman).filter(Serviceman.id == int(serviceman_id)).first()
        
    all_meds = db.query(Medication).order_by(Medication.name).all()
        
    return render(
        "cdss/medications.html", request, 
        current_user=current_user, 
        meds_by_diag=meds_by_diag, 
        diagnoses_json=json.dumps(diagnoses), 
        serviceman_id=serviceman_id, 
        sm=sm,
        all_meds=all_meds
    )

@router.post("/cdss/plan", response_class=HTMLResponse)
async def cdss_plan(request: Request, diagnoses: str = Form(...), selected_meds: str = Form(...), serviceman_id: str = Form(""), db: Session = Depends(get_db), current_user: User = Depends(require_medical_staff)):
    meds_list = json.loads(selected_meds) if selected_meds else []
    
    sm = None
    if serviceman_id:
        sm = db.query(Serviceman).filter(Serviceman.id == int(serviceman_id)).first()
    
    all_meds = db.query(Medication).order_by(Medication.name).all()
    today = date.today().isoformat()
        
    return render(
        "cdss/plan.html", request, 
        current_user=current_user, 
        diagnoses_json=diagnoses, 
        meds_list=meds_list, 
        serviceman_id=serviceman_id, 
        sm=sm,
        all_meds=all_meds,
        today=today
    )

@router.post("/cdss/save")
async def cdss_save(
    request: Request,
    serviceman_id: str = Form(""),
    diagnoses_json: str = Form(...),
    start_date: str = Form(None),
    urgent_meds: list[str] = Form([]),
    urgent_dosages: list[str] = Form([]),
    urgent_freqs: list[str] = Form([]),
    urgent_days: list[int] = Form([]),
    systemic_meds: list[str] = Form([]),
    systemic_dosages: list[str] = Form([]),
    systemic_freqs: list[str] = Form([]),
    systemic_days: list[int] = Form([]),
    procedures_text: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_medical_staff)
):
    sm_id = int(serviceman_id) if serviceman_id else None

    t_date = date.today()
    if start_date:
        try: t_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError: pass

    # 1. Создаем общий план
    treatment = TreatmentRecord(
        serviceman_id=sm_id,
        doctor_id=current_user.id,
        diagnoses=diagnoses_json,
        start_date=t_date
    )
    db.add(treatment)
    db.flush()

    # 2. Сохраняем срочные препараты
    for i in range(len(urgent_meds)):
        med_str = urgent_meds[i]
        med_id = int(med_str) if med_str.isdigit() else None
        
        # ИСПРАВЛЕНО: Проверка на None
        med_obj = db.query(Medication).get(med_id) if med_id else None
        med_name = med_obj.name if med_obj else med_str
        
        db.add(Prescription(
            treatment_id=treatment.id, medication_id=med_id, medication_name=med_name,
            dosage=urgent_dosages[i], frequency=urgent_freqs[i], duration_days=urgent_days[i],
            quantity=urgent_days[i] * 3, is_urgent=True, category="urgent"
        ))

    # 3. Сохраняем системные препараты
    for i in range(len(systemic_meds)):
        med_str = systemic_meds[i]
        med_id = int(med_str) if med_str.isdigit() else None
        
        # ИСПРАВЛЕНО: Проверка на None
        med_obj = db.query(Medication).get(med_id) if med_id else None
        med_name = med_obj.name if med_obj else med_str

        db.add(Prescription(
            treatment_id=treatment.id, medication_id=med_id, medication_name=med_name,
            dosage=systemic_dosages[i], frequency=systemic_freqs[i], duration_days=systemic_days[i],
            quantity=systemic_days[i] * 3, is_urgent=False, category="systemic"
        ))

    # 4. Сохраняем процедуры
    if procedures_text.strip():
        db.add(Prescription(
            treatment_id=treatment.id, medication_id=None, medication_name=procedures_text.strip(),
            dosage="-", frequency="-", duration_days=1, quantity=1, is_urgent=False, category="procedure"
        ))

    # 5. Создаем запись в амбулаторном журнале ТОЛЬКО если выбран пациент
    if sm_id:
        diagnoses_list = json.loads(diagnoses_json)
        outpatient = OutpatientRecord(
            serviceman_id=sm_id,
            doctor_id=current_user.id,
            visit_date=date.today(),
            diagnosis=" + ".join(diagnoses_list),
            treatment="План лечения сформирован (CDSS)",
            outcome="Направлен на лечение"
        )
        db.add(outpatient)
        db.flush()
        treatment.outpatient_record_id = outpatient.id

    audit(db, current_user, "cdss.create_plan", "treatment_record", treatment.id, {"serviceman": sm_id})
    db.commit()

    if sm_id:
        return RedirectResponse(url=f"/servicemen/{sm_id}?message=План+лечения+сохранен+в+журнал", status_code=303)
    else:
        return RedirectResponse(url="/cdss?message=План+сформирован+(без+привязки+к+пациенту)", status_code=303)