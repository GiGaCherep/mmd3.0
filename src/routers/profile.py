import re
from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user_web
from models import User
from security import verify_password, get_password_hash
from core.templates import render
from utils import audit

router = APIRouter(tags=["Profile"])

PWD_CHECKS = [
    (re.compile(r"[A-ZА-Я]"), "заглавная буква"),
    (re.compile(r"[a-zа-я]"), "строчная буква"),
    (re.compile(r"\d"), "цифра"),
    (re.compile(r"[!@#$%^&*()_\-+=\[\]{};:'\",.<>/?\\|`~]"), "спецсимвол"),
]


def _validate_password(pwd: str) -> list[str]:
    errors = []
    if len(pwd) < 12:
        errors.append("минимум 12 символов")
    for pattern, name in PWD_CHECKS:
        if not pattern.search(pwd):
            errors.append(name)
    return errors


@router.get("/profile", response_class=HTMLResponse)
async def profile_page(request: Request, current_user: User = Depends(get_current_user_web)):
    return render("profile.html", request, current_user=current_user)


@router.post("/profile/password", response_class=HTMLResponse)
async def change_password(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_web)
):
    def error_page(msg: str):
        return render("profile.html", request, current_user=current_user, error=msg)

    if not verify_password(old_password, current_user.password_hash):
        return error_page("Неверный текущий пароль")

    errors = _validate_password(new_password)
    if errors:
        return error_page("Пароль слишком слабый. Не хватает: " + ", ".join(errors))

    if new_password != confirm_password:
        return error_page("Новые пароли не совпадают")

    current_user.password_hash = get_password_hash(new_password)
    audit(db, current_user, "user.change_password", "user", current_user.id)
    db.commit()

    return RedirectResponse(url="/profile?message=Пароль+успешно+изменен", status_code=303)