import json
from datetime import datetime, date
from sqlalchemy import text
from sqlalchemy.orm import Session
from models import *

MODELS_ORDER = [
    Role, AppSetting, Unit, User, Serviceman,
    MedicationCategory, StorageLocation, Medication,
    StockTransaction, Document, DocumentApproval, DocumentSignature,
    Notification, AuditLog, MedicalRecord, OutpatientRecord,
    TreatmentRecord, Prescription,
]

SUPPORTED_VERSION = "1.0"


def _serialize(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return {"__t": "dt", "v": v.isoformat()}
    if isinstance(v, date):
        return {"__t": "d", "v": v.isoformat()}
    return v


def _deserialize(v):
    if isinstance(v, dict) and "__t" in v:
        if v["__t"] == "dt":
            return datetime.fromisoformat(v["v"])
        if v["__t"] == "d":
            return date.fromisoformat(v["v"])
    return v


def export_all(db: Session) -> dict:
    data = {
        "_meta": {
            "app": "military-med-docs",
            "exported_at": datetime.utcnow().isoformat(),
            "version": SUPPORTED_VERSION,
            "counts": {},
        }
    }
    for model in MODELS_ORDER:
        name = model.__tablename__
        rows = db.query(model).all()
        data[name] = [
            {c.name: _serialize(getattr(row, c.name)) for c in model.__table__.columns}
            for row in rows
        ]
        data["_meta"]["counts"][name] = len(rows)
    return data


def import_all(db: Session, data: dict) -> tuple[bool, str]:
    meta = data.get("_meta", {})
    if meta.get("app") != "military-med-docs":
        return False, "Неверный формат файла резервной копии"
    if meta.get("version") != SUPPORTED_VERSION:
        return False, f"Несовместимая версия резервной копии: {meta.get('version')}"

    is_sqlite = "sqlite" in str(db.bind.url)
    try:
        for model in reversed(MODELS_ORDER):
            db.query(model).delete()
            if is_sqlite:
                try:
                    db.execute(
                        text("DELETE FROM sqlite_sequence WHERE name = :n"),
                        {"n": model.__tablename__},
                    )
                except Exception:
                    pass
        db.flush()

        for model in MODELS_ORDER:
            name = model.__tablename__
            for row_data in data.get(name, []):
                db.add(model(**{k: _deserialize(v) for k, v in row_data.items()}))
            db.flush()

        db.commit()
        return True, "Данные успешно восстановлены"
    except Exception as e:
        db.rollback()
        return False, f"Ошибка восстановления: {e}"