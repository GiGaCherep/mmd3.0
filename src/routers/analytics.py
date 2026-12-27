from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import get_db
from dependencies import get_current_user_web
from models import User, MedicalRecord, StockTransaction, Medication
from core.templates import render

router = APIRouter(tags=["Analytics"])


@router.get("/analytics", response_class=HTMLResponse)
async def analytics_page(request: Request, current_user: User = Depends(get_current_user_web)):
    return render("analytics.html", request, current_user=current_user)


@router.get("/api/analytics/data")
async def get_analytics_data(db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    # 1. Заболеваемость по месяцам
    morbidity_data = db.query(
        func.strftime("%Y-%m", MedicalRecord.created_at).label("month"),
        func.count(MedicalRecord.id).label("count"),
    ).group_by("month").order_by("month").all()

    morbidity_labels = [row.month for row in morbidity_data]
    morbidity_counts = [row.count for row in morbidity_data]

    # 2. Топ-5 диагнозов
    top_diseases = db.query(
        MedicalRecord.diagnosis,
        func.count(MedicalRecord.id).label("count"),
    ).group_by(MedicalRecord.diagnosis).order_by(func.count(MedicalRecord.id).desc()).limit(5).all()

    disease_labels = [row.diagnosis for row in top_diseases]
    disease_counts = [row.count for row in top_diseases]

    # 3. Расход лекарств (топ-5 по количеству) — один JOIN вместо N+1
    top_meds = (
        db.query(Medication.name, func.sum(StockTransaction.amount).label("total_amount"))
        .join(Medication, StockTransaction.medication_id == Medication.id)
        .filter(StockTransaction.amount < 0)
        .group_by(Medication.id, Medication.name)
        .order_by(func.sum(StockTransaction.amount).asc())
        .limit(5)
        .all()
    )
    med_labels = [row.name for row in top_meds]
    med_counts = [abs(row.total_amount) for row in top_meds]

    return {
        "morbidity": {"labels": morbidity_labels, "data": morbidity_counts},
        "diseases": {"labels": disease_labels, "data": disease_counts},
        "medications": {"labels": med_labels, "data": med_counts},
    }