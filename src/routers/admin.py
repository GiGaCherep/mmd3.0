from fastapi import APIRouter, Depends, Request, Form, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session, joinedload
from datetime import datetime
import re
import json
import uuid
from pathlib import Path

from database import get_db
from dependencies import get_current_user_web, require_admin
from models import (
    User, Role, AuditLog, Notification, AppSetting, Unit,
    Document, DocumentApproval, DocumentSignature,
    MedicalRecord, OutpatientRecord, TreatmentRecord, StockTransaction,
)
from security import get_password_hash
from core.templates import render, invalidate_app_settings
from core.config import UPLOADS_DIR
from utils import audit, is_safe_file
import backup_service

router = APIRouter(tags=["Admin"])

MAX_LOGO_SIZE = 5 * 1024 * 1024


def _unit_tree_has_data(db: Session, unit: Unit) -> bool:
    if unit.users or unit.servicemen or unit.medications:
        return True
    children = db.query(Unit).filter(Unit.parent_id == unit.id).all()
    for ch in children:
        if _unit_tree_has_data(db, ch):
            return True
    return False


@router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    items = db.query(Notification).filter(Notification.user_id == current_user.id).order_by(Notification.created_at.desc()).all()
    return render("notifications.html", request, current_user=current_user, items=items)


@router.post("/notifications/{nid}/read")
async def notification_read(nid: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    n = db.query(Notification).filter(Notification.id == nid, Notification.user_id == current_user.id).first()
    if n:
        n.is_read = True
        db.commit()
    return RedirectResponse(url="/notifications", status_code=303)


@router.post("/notifications/read-all")
async def notifications_read_all(db: Session = Depends(get_db), current_user: User = Depends(get_current_user_web)):
    db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).update({"is_read": True})
    db.commit()
    return RedirectResponse(url="/notifications", status_code=303)


@router.get("/admin/audit", response_class=HTMLResponse)
async def audit_page(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    logs = db.query(AuditLog).options(joinedload(AuditLog.actor)).order_by(AuditLog.created_at.desc()).limit(200).all()
    return render("audit_log.html", request, current_user=current_user, logs=logs)


@router.get("/admin/users", response_class=HTMLResponse)
async def admin_users_list(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    users = db.query(User).options(joinedload(User.role), joinedload(User.unit)).order_by(User.id).all()
    roles = db.query(Role).order_by(Role.name).all()
    units = db.query(Unit).order_by(Unit.name).all()
    return render("admin_users.html", request, current_user=current_user, users=users,
                  roles=roles, units=units,
                  message=request.query_params.get("message"),
                  error=request.query_params.get("error"))


@router.post("/admin/users")
async def admin_user_create(
    username: str = Form(...),
    password: str = Form(...),
    full_name: str = Form(""),
    rank: str = Form(""),
    position: str = Form(""),
    role_id: int = Form(...),
    unit_id: str = Form(""),
    is_active: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    if not re.fullmatch(r"[a-zA-Z0-9._-]{3,32}", username):
        return RedirectResponse(url="/admin/users?error=Неверный+логин", status_code=303)
    if db.query(User).filter(User.username == username).first():
        return RedirectResponse(url="/admin/users?error=Логин+занят", status_code=303)
    if len(password) < 12:
        return RedirectResponse(url="/admin/users?error=Пароль+короткий", status_code=303)
    if not full_name.strip():
        return RedirectResponse(url="/admin/users?error=Укажите+ФИО", status_code=303)
    if not position.strip():
        return RedirectResponse(url="/admin/users?error=Укажите+должность", status_code=303)

    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        return RedirectResponse(url="/admin/users?error=Роль+не+найдена", status_code=303)

    unit_id_int = int(unit_id) if unit_id and unit_id.isdigit() else None
    if unit_id and unit_id_int is None:
        return RedirectResponse(url="/admin/users?error=Некорректное+подразделение", status_code=303)
    if unit_id_int and not db.query(Unit).filter(Unit.id == unit_id_int).first():
        return RedirectResponse(url="/admin/users?error=Подразделение+не+найдено", status_code=303)

    db_user = User(
        username=username,
        password_hash=get_password_hash(password),
        full_name=full_name.strip(),
        rank=rank.strip() or None,
        position=position.strip(),
        role_id=role.id,
        unit_id=unit_id_int,
        is_active=bool(is_active),
    )
    db.add(db_user)
    db.commit()
    return RedirectResponse(url="/admin/users?message=Пользователь+создан", status_code=303)


@router.get("/admin/settings", response_class=HTMLResponse)
async def admin_settings_page(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    settings_db = db.query(AppSetting).all()
    settings = {s.key: s.value for s in settings_db}
    return render("admin_settings.html", request, current_user=current_user, settings=settings,
                  message=request.query_params.get("message"))


@router.post("/admin/settings", response_class=HTMLResponse)
async def admin_settings_submit(
    request: Request,
    part_name: str = Form(...),
    logo: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    name_setting = db.query(AppSetting).filter(AppSetting.key == "part_name").first()
    if name_setting:
        name_setting.value = part_name
    else:
        db.add(AppSetting(key="part_name", value=part_name))

    if logo and logo.filename:
        ext = Path(logo.filename).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".ico"):
            return RedirectResponse(url="/admin/settings?error=Недопустимый+формат+логотипа", status_code=303)

        content = await logo.read()
        if len(content) > MAX_LOGO_SIZE:
            return RedirectResponse(url="/admin/settings?error=Логотип+слишком+большой", status_code=303)

        if ext == ".ico":
            if not content.startswith(b"\x00\x00\x01\x00"):
                return RedirectResponse(url="/admin/settings?error=Недопустимое+содержимое+ICO", status_code=303)
        elif not is_safe_file(content, ext):
            return RedirectResponse(url="/admin/settings?error=Содержимое+файла+не+соответствует+расширению", status_code=303)

        safe_name = f"logo_{uuid.uuid4().hex}{ext}"
        dest = UPLOADS_DIR / safe_name
        dest.write_bytes(content)

        logo_setting = db.query(AppSetting).filter(AppSetting.key == "logo_path").first()
        if logo_setting and logo_setting.value and logo_setting.value.startswith("/uploads/"):
            old_file = UPLOADS_DIR / Path(logo_setting.value).name
            if old_file.exists():
                try:
                    old_file.unlink()
                except Exception:
                    pass

        if logo_setting:
            logo_setting.value = f"/uploads/{safe_name}"
        else:
            db.add(AppSetting(key="logo_path", value=f"/uploads/{safe_name}"))

    db.commit()
    invalidate_app_settings()
    return RedirectResponse(url="/admin/settings?message=Настройки+сохранены", status_code=303)


@router.get("/admin/structure", response_class=HTMLResponse)
async def admin_structure_page(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    units = db.query(Unit).order_by(Unit.unit_type, Unit.name).all()
    return render("admin_structure.html", request, current_user=current_user, units=units,
                  message=request.query_params.get("message"),
                  error=request.query_params.get("error"))


@router.post("/admin/structure")
async def admin_structure_add(
    name: str = Form(...),
    unit_type: str = Form(...),
    parent_id: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    parent_id_int = int(parent_id) if parent_id and parent_id.isdigit() else None
    if parent_id and parent_id_int is None:
        return RedirectResponse(url="/admin/structure?error=Некорректное+родительское+подразделение", status_code=303)
    if parent_id_int and not db.query(Unit).filter(Unit.id == parent_id_int).first():
        return RedirectResponse(url="/admin/structure?error=Родительское+подразделение+не+найдено", status_code=303)

    new_unit = Unit(name=name, unit_type=unit_type, parent_id=parent_id_int)
    db.add(new_unit)
    db.commit()
    return RedirectResponse(url="/admin/structure?message=Подразделение+добавлено", status_code=303)


@router.post("/admin/structure/{unit_id}/delete")
async def admin_structure_delete(unit_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        return RedirectResponse(url="/admin/structure?error=Не+найдено", status_code=303)
    if _unit_tree_has_data(db, unit):
        return RedirectResponse(url="/admin/structure?error=Нельзя+удалить:+подразделение+или+вложенные+содержат+данные", status_code=303)
    db.delete(unit)
    db.commit()
    return RedirectResponse(url="/admin/structure?message=Подразделение+удалено", status_code=303)


@router.get("/admin/users/{user_id}/edit", response_class=HTMLResponse)
async def admin_user_edit_form(user_id: int, request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    user = db.query(User).options(joinedload(User.role), joinedload(User.unit)).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/admin/users?error=Пользователь+не+найден", status_code=303)
    roles = db.query(Role).order_by(Role.name).all()
    units = db.query(Unit).order_by(Unit.name).all()
    return render("admin_user_edit.html", request, current_user=current_user, user=user, roles=roles, units=units, error=None)


@router.post("/admin/users/{user_id}/edit", response_class=HTMLResponse)
async def admin_user_edit_submit(
    user_id: int,
    request: Request,
    username: str = Form(...),
    full_name: str = Form(""),
    rank: str = Form(""),
    position: str = Form(""),
    role_id: int = Form(...),
    unit_id: str = Form(""),
    is_active: str | None = Form(None),
    new_password: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/admin/users?error=Пользователь+не+найден", status_code=303)

    roles = db.query(Role).order_by(Role.name).all()
    units = db.query(Unit).order_by(Unit.name).all()

    def error_page(msg: str):
        return render("admin_user_edit.html", request, current_user=current_user, user=user, roles=roles, units=units, error=msg)

    if not re.fullmatch(r"[a-zA-Z0-9._-]{3,32}", username):
        return error_page("Неверный формат логина")
    if db.query(User).filter(User.username == username, User.id != user_id).first():
        return error_page("Логин уже занят другим пользователем")
    if not full_name.strip():
        return error_page("Укажите ФИО")
    if not position.strip():
        return error_page("Укажите должность")

    new_role = db.query(Role).filter(Role.id == role_id).first()
    if not new_role:
        return error_page("Роль не найдена")

    unit_id_int = int(unit_id) if unit_id and unit_id.isdigit() else None
    if unit_id and unit_id_int is None:
        return error_page("Некорректное подразделение")
    if unit_id_int and not db.query(Unit).filter(Unit.id == unit_id_int).first():
        return error_page("Подразделение не найдено")

    if user.id == current_user.id:
        if not bool(is_active):
            return error_page("Нельзя деактивировать самого себя")
        if new_role.id != user.role_id:
            return error_page("Нельзя изменить роль самому себе")

    was_active_admin = user.role.name == "admin" and user.is_active
    will_be_active_admin = new_role.name == "admin" and bool(is_active)
    if was_active_admin and not will_be_active_admin:
        other_admins = db.query(User).join(Role).filter(Role.name == "admin", User.is_active.is_(True), User.id != user.id).count()
        if other_admins == 0:
            return error_page("Нельзя разжаловать или деактивировать последнего администратора")

    if new_password and len(new_password) < 12:
        return error_page("Пароль должен быть не короче 12 символов")

    user.username = username
    user.full_name = full_name.strip()
    user.rank = rank.strip() or None
    user.position = position.strip()
    user.role_id = new_role.id
    user.unit_id = unit_id_int
    user.is_active = bool(is_active)
    if new_password:
        user.password_hash = get_password_hash(new_password)

    audit(db, current_user, "user.edit", "user", user.id, {"username": username})
    db.commit()
    return RedirectResponse(url="/admin/users?message=Пользователь+обновлён", status_code=303)


@router.post("/admin/users/{user_id}/deactivate")
async def admin_user_deactivate(user_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/admin/users?error=Не+найден", status_code=303)
    if user.id == current_user.id:
        return RedirectResponse(url="/admin/users?error=Нельзя+деактивировать+себя", status_code=303)
    if user.role.name == "admin":
        active_admins = db.query(User).join(Role).filter(Role.name == "admin", User.is_active.is_(True), User.id != user_id).count()
        if active_admins == 0:
            return RedirectResponse(url="/admin/users?error=Последний+админ", status_code=303)
    user.is_active = False
    db.commit()
    return RedirectResponse(url="/admin/users?message=Пользователь+деактивирован", status_code=303)


@router.post("/admin/users/{user_id}/activate")
async def admin_user_activate(user_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        user.is_active = True
        db.commit()
    return RedirectResponse(url="/admin/users?message=Пользователь+активирован", status_code=303)


@router.post("/admin/users/{user_id}/delete")
async def admin_user_delete(user_id: int, confirm_username: str = Form(...), db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/admin/users?error=Не+найден", status_code=303)
    if confirm_username.strip() != user.username:
        return RedirectResponse(url="/admin/users?error=Логин+не+совпадает", status_code=303)
    if user.id == current_user.id:
        return RedirectResponse(url="/admin/users?error=Нельзя+удалить+себя", status_code=303)
    if user.role.name == "admin":
        other_admins = db.query(User).join(Role).filter(Role.name == "admin", User.is_active.is_(True), User.id != user_id).count()
        if other_admins == 0:
            return RedirectResponse(url="/admin/users?error=Последний+админ", status_code=303)

    linked = (
        db.query(Document).filter(Document.author_id == user.id).first()
        or db.query(DocumentApproval).filter(DocumentApproval.approver_id == user.id).first()
        or db.query(DocumentSignature).filter(DocumentSignature.signer_id == user.id).first()
        or db.query(MedicalRecord).filter(MedicalRecord.doctor_id == user.id).first()
        or db.query(OutpatientRecord).filter(OutpatientRecord.doctor_id == user.id).first()
        or db.query(TreatmentRecord).filter(TreatmentRecord.doctor_id == user.id).first()
        or db.query(StockTransaction).filter(StockTransaction.user_id == user.id).first()
        or db.query(AuditLog).filter(AuditLog.actor_id == user.id).first()
        or db.query(Notification).filter(Notification.user_id == user.id).first()
    )
    if linked:
        return RedirectResponse(url="/admin/users?error=У+пользователя+есть+история+в+системе,+используйте+деактивацию", status_code=303)

    db.delete(user)
    db.commit()
    return RedirectResponse(url="/admin/users?message=Пользователь+удалён", status_code=303)


@router.get("/admin/backup", response_class=HTMLResponse)
async def backup_page(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    stats = {model.__tablename__: db.query(model).count() for model in backup_service.MODELS_ORDER}
    return render("admin_backup.html", request, current_user=current_user, stats=stats,
                  message=request.query_params.get("message"),
                  error=request.query_params.get("error"))


@router.get("/admin/backup/export")
async def backup_export(db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    data = backup_service.export_all(db)
    content = json.dumps(data, ensure_ascii=False, indent=2)
    filename = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    audit(db, current_user, "backup.export", "system")
    db.commit()
    return StreamingResponse(iter([content.encode("utf-8")]), media_type="application/json",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/admin/backup/import", response_class=HTMLResponse)
async def backup_import(
    request: Request,
    confirm: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    if confirm.strip().upper() != "ВОССТАНОВИТЬ":
        return RedirectResponse(url="/admin/backup?error=Введите+ВОССТАНОВИТЬ", status_code=303)
    content = await file.read()
    try:
        data = json.loads(content.decode("utf-8"))
    except Exception:
        return RedirectResponse(url="/admin/backup?error=Файл+не+является+корректным+JSON", status_code=303)
    if data.get("_meta", {}).get("app") != "military-med-docs":
        return RedirectResponse(url="/admin/backup?error=Неверный+формат", status_code=303)
    ok, msg = backup_service.import_all(db, data)
    if not ok:
        return RedirectResponse(url=f"/admin/backup?error={msg}", status_code=303)
    audit(db, current_user, "backup.import", "system")
    db.commit()
    return RedirectResponse(url="/admin/backup?message=Данные+восстановлены", status_code=303)