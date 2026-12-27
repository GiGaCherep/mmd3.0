import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.orm import Session
from models import AuditLog, Notification, User
from core.config import CLASSIFICATION_ACCESS, TRANSITIONS


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc).replace(tzinfo=None)


def compute_hash(path: Path) -> str:
    """SHA-256 хеш файла."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(db: Session, actor: User | None, action: str,
          target_type: str = None, target_id: int = None, details: dict = None) -> None:
    actor_id = getattr(actor, "id", None)
    if actor_id is None:
        return
    db.add(AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=json.dumps(details, ensure_ascii=False) if details else None,
    ))


def notify(db: Session, user_id: int, document_id: int | None, message: str) -> None:
    db.add(Notification(user_id=user_id, document_id=document_id, message=message))


def can_transition(user: User, from_status: str, to_status: str) -> bool:
    allowed = TRANSITIONS.get((from_status, to_status))
    return bool(allowed and user.role and user.role.name in allowed)


def can_view_classification(user: User, classification: str) -> bool:
    allowed_roles = CLASSIFICATION_ACCESS.get(classification)
    return bool(allowed_roles and user.role and user.role.name in allowed_roles)


MAGIC_SIGNATURES = {
    b"%PDF": "pdf",
    b"\xff\xd8\xff": "jpg",
    b"\x89PNG\r\n\x1a\n": "png",
    b"PK\x03\x04": "docx",
    b"\x00\x00\x01\x00": "ico",
}


def is_safe_file(content: bytes, expected_ext: str) -> bool:
    """Проверяет, что начало файла соответствует заявленному расширению."""
    expected = expected_ext.replace(".", "").lower()
    if expected in ("jpg", "jpeg"):
        return content.startswith(b"\xff\xd8\xff")
    for magic, ext in MAGIC_SIGNATURES.items():
        if content.startswith(magic):
            if ext == expected:
                return True
    return False