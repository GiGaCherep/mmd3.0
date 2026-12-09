from fastapi import APIRouter, Depends, Body, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from dependencies import get_current_user_web
from models import Serviceman, User
from utils import audit

router = APIRouter(prefix="/api", tags=["API"])

@router.post("/servicemen/quick-add")
async def api_serviceman_quick_add(
    full_name: str = Body(...),
    rank: str = Body(...),
    service_number: str = Body(""),
    unit: str = Body(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    if service_number and db.query(Serviceman).filter(Serviceman.service_number == service_number).first():
        raise HTTPException(status_code=400, detail="Военнослужащий с таким номером жетона уже существует")

    sm = Serviceman(
        full_name=full_name, rank=rank, 
        service_number=service_number or None,
        unit=unit or "Не указано",
        military_unit="Не указано"
    )
    db.add(sm)
    db.flush()
    audit(db, current_user, "serviceman.create_quick", "serviceman", sm.id, {"name": full_name})
    db.commit()

    return {"id": sm.id, "full_name": sm.full_name, "rank": sm.rank, "service_number": sm.service_number or "", "unit": sm.unit}