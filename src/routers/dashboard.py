from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from dependencies import get_current_user_web
from models import Document, Notification, User, OutpatientRecord, MedicalRecord, StockTransaction, Medication
from schemas import CLASSIFICATIONS
from core.config import STATUS_LABELS
from core.templates import render
from utils import utc_now, can_view_classification
import pdf_reports

router = APIRouter(tags=["Dashboard"])

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    accessible = [c for c in CLASSIFICATIONS if can_view_classification(current_user, c)]
    base_query = db.query(Document).filter(Document.classification.in_(accessible))
    
    total = base_query.count()
    last_week = base_query.filter(Document.created_at >= utc_now() - timedelta(days=7)).count()
    on_review = base_query.filter(Document.status == "review").count()
    recent = base_query.options(joinedload(Document.author), joinedload(Document.target_unit)).order_by(Document.created_at.desc()).limit(10).all()
    unread_notifications = db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).count()

    return render("dashboard.html", request, current_user=current_user, stats={"total": total, "last_week": last_week, "on_review": on_review}, documents=recent, status_labels=STATUS_LABELS, unread_notifications=unread_notifications, message=request.query_params.get("message"), error=request.query_params.get("error"))

@router.get("/reports", response_class=HTMLResponse)
async def reports_page(
    request: Request, 
    start_date: str = "", 
    end_date: str = "", 
    report_type: str = "all",
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_user_web)
):
    start = None
    end = None
    if start_date:
        try: start = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError: pass
    if end_date:
        try: end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError: pass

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
        if start: q_medical = q_medical.filter(func.date(MedicalRecord.created_at) >= start)
        if end: q_medical = q_medical.filter(func.date(MedicalRecord.created_at) <= end)
        medicals = q_medical.order_by(MedicalRecord.created_at.desc()).all()

    if report_type in ["all", "meds"]:
        q_meds = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman), joinedload(StockTransaction.user)).filter(StockTransaction.amount < 0)
        if start: q_meds = q_meds.filter(func.date(StockTransaction.created_at) >= start)
        if end: q_meds = q_meds.filter(func.date(StockTransaction.created_at) <= end)
        meds = q_meds.order_by(StockTransaction.created_at.desc()).all()

    return render(
        "reports.html", request,
        current_user=current_user,
        start_date=start_date,
        end_date=end_date,
        report_type=report_type,
        outpatients=outpatients,
        medicals=medicals,
        meds=meds
    )

@router.get("/reports/export")
async def export_reports_pdf(
    start_date: str = "", 
    end_date: str = "", 
    report_type: str = "all",
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_user_web)
):
    start = None
    end = None
    if start_date:
        try: start = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError: pass
    if end_date:
        try: end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError: pass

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
        if start: q_medical = q_medical.filter(func.date(MedicalRecord.created_at) >= start)
        if end: q_medical = q_medical.filter(func.date(MedicalRecord.created_at) <= end)
        medicals = q_medical.order_by(MedicalRecord.created_at.desc()).all()

    if report_type in ["all", "meds"]:
        q_meds = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman), joinedload(StockTransaction.user)).filter(StockTransaction.amount < 0)
        if start: q_meds = q_meds.filter(func.date(StockTransaction.created_at) >= start)
        if end: q_meds = q_meds.filter(func.date(StockTransaction.created_at) <= end)
        meds = q_meds.order_by(StockTransaction.created_at.desc()).all()

    pdf_buffer = pdf_reports.generate_pdf_report(outpatients, medicals, meds, start_date, end_date, report_type)

    headers = {
        'Content-Disposition': 'attachment; filename="report.pdf"'
    }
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

    headers = {
        'Content-Disposition': f'attachment; filename="vedomost_{med_name}.pdf"'
    }
    return StreamingResponse(pdf_buffer, media_type="application/pdf", headers=headers)

# --- НОВЫЕ ПЕЧАТНЫЕ ФОРМЫ ---

@router.get("/reports/print", response_class=HTMLResponse)
async def reports_print(request: Request, start_date: str = "", end_date: str = "", report_type: str = "all", db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    start, end = None, None
    if start_date:
        try: start = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError: pass
    if end_date:
        try: end = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError: pass

    outpatients, medicals, meds = [], [], []

    if report_type in ["all", "outpatient"]:
        q = db.query(OutpatientRecord).options(joinedload(OutpatientRecord.serviceman), joinedload(OutpatientRecord.doctor))
        if start: q = q.filter(OutpatientRecord.visit_date >= start)
        if end: q = q.filter(OutpatientRecord.visit_date <= end)
        outpatients = q.order_by(OutpatientRecord.visit_date.desc()).all()

    if report_type in ["all", "medical"]:
        q = db.query(MedicalRecord).options(joinedload(MedicalRecord.serviceman), joinedload(MedicalRecord.doctor))
        if start: q = q.filter(func.date(MedicalRecord.created_at) >= start)
        if end: q = q.filter(func.date(MedicalRecord.created_at) <= end)
        medicals = q.order_by(MedicalRecord.created_at.desc()).all()

    if report_type in ["all", "meds"]:
        q = db.query(StockTransaction).options(joinedload(StockTransaction.medication), joinedload(StockTransaction.serviceman)).filter(StockTransaction.amount < 0)
        if start: q = q.filter(func.date(StockTransaction.created_at) >= start)
        if end: q = q.filter(func.date(StockTransaction.created_at) <= end)
        meds = q.order_by(StockTransaction.created_at.desc()).all()

    date_range = f"с {start_date} по {end_date}" if start_date or end_date else "за всё время"
    return render("reports_print.html", request, current_user=current_user, outpatients=outpatients, medicals=medicals, meds=meds, report_type=report_type, date_range=date_range)

@router.get("/reports/dispense/print", response_class=HTMLResponse)
async def dispense_print(request: Request, med_id: str = "", start_date: str = "", end_date: str = "", db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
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
    date_range = f"с {start_date} по {end_date}" if start_date or end_date else "за всё время"
    return render("reports_dispense_print.html", request, current_user=current_user, transactions=transactions, med_name=med_name, date_range=date_range)