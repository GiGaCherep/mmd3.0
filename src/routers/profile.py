from fastapi import APIRouter, Depends, Request, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user_web
from models import User
from security import verify_password, get_password_hash
from core.templates import render
from utils import audit

router = APIRouter(tags=["Profile"])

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
    
    if len(new_password) < 12:
        return error_page("Новый пароль должен быть не короче 12 символов")
        
    if new_password != confirm_password:
        return error_page("Новые пароли не совпадают")

    current_user.password_hash = get_password_hash(new_password)
    audit(db, current_user, "user.change_password", "user", current_user.id)
    db.commit()

    return RedirectResponse(url="/profile?message=Пароль+успешно+изменен", status_code=303)