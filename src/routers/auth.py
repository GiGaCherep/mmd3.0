from fastapi import APIRouter, Depends, Request, Form, status, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from database import get_db
from models import User
from security import verify_password, create_access_token, ACCESS_TOKEN_EXPIRE_MINUTES
from core.templates import render
from core.rate_limit import check_login_rate_limit, register_failed_login, reset_login_attempts
from utils import audit # <-- Импортируем функцию аудита

router = APIRouter(tags=["Auth"])

@router.get("/", response_class=HTMLResponse)
async def home(request: Request, message: str = ""):
    return render("index.html", request, success=message)

@router.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    
    try:
        check_login_rate_limit(client_ip)
    except HTTPException as e:
        return render("index.html", request, error=e.detail)

    user = db.query(User).filter(User.username == username).first()
    
    if not user or not verify_password(password, user.password_hash):
        register_failed_login(client_ip)
        # Логируем неудачную попытку (если пользователь существует)
        if user:
            audit(db, user, "login_failed", "user", user.id, {"ip": client_ip})
            db.commit()
        return render("index.html", request, error="Неверный логин или пароль")
        
    if not user.is_active:
        return render("index.html", request, error="Учётная запись деактивирована")
    
    reset_login_attempts(client_ip)
    
    # Логируем успешный вход
    audit(db, user, "login", "user", user.id, {"ip": client_ip})
    db.commit()

    token = create_access_token({"sub": user.username, "role": user.role.name})
    response = RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(key="access_token", value=token, httponly=True, secure=False, samesite="lax", max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    return response

@router.post("/logout")
async def logout(
    request: Request,
    db: Session = Depends(get_db),
    # Получаем пользователя до удаления куки, чтобы записать его выход
    current_user: User = Depends(lambda r: None) # Заглушка, см. примечание ниже
):
    # Для простоты и избежания циклических импортов мы не будем логировать выход через Depends,
    # так как при удалении куки текущий пользователь уже не определяется.
    # Если нужно, можно передать токен и распарсить.
    
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("access_token")
    return response