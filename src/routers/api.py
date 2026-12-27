from fastapi import APIRouter, Depends, Body, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from dependencies import require_medical_staff
from models import Serviceman, User, Unit
from utils import audit

router = APIRouter(prefix="/api", tags=["API"])


@router.post("/servicemen/quick-add")
async def api_serviceman_quick_add(
    full_name: str = Body(...),
    rank: str = Body(...),
    service_number: str = Body(""),
    unit: str = Body(""),
    unit_id: int | None = Body(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_medical_staff)
):
    if len(full_name) > 255 or len(rank) > 64:
        raise HTTPException(status_code=400, detail="Слишком длинные ФИО или звание")
    if service_number and db.query(Serviceman).filter(Serviceman.service_number == service_number).first():
        raise HTTPException(status_code=400, detail="Военнослужащий с таким номером жетона уже существует")

    unit_obj = None
    if unit_id:
        unit_obj = db.query(Unit).filter(Unit.id == unit_id).first()
        if not unit_obj:
            raise HTTPException(status_code=400, detail="Подразделение не найдено")

    sm = Serviceman(
        full_name=full_name, rank=rank,
        service_number=service_number or None,
        unit_id=unit_obj.id if unit_obj else None,
        unit=unit_obj.name if unit_obj else (unit or "Не указано"),
        military_unit="Не указано"
    )
    db.add(sm)
    db.flush()
    audit(db, current_user, "serviceman.create_quick", "serviceman", sm.id, {"name": full_name})
    db.commit()

    return {"id": sm.id, "full_name": sm.full_name, "rank": sm.rank, "service_number": sm.service_number or "", "unit": sm.unit}