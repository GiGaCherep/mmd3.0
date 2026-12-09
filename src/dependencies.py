import os
from fastapi import Cookie, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session, joinedload
from database import get_db
from models import User

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY не задан в .env.")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login", auto_error=False)

async def _user_from_token(token: str, db: Session) -> User:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Невалидный токен", headers={"WWW-Authenticate": "Bearer"})
    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="В токене отсутствует sub")
    user = db.query(User).options(joinedload(User.role)).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пользователь не найден или деактивирован")
    return user

async def get_current_user_api(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    if not token: raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется токен")
    return await _user_from_token(token, db)

async def get_current_user_web(access_token: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> User:
    if not access_token: raise HTTPException(status_code=401, detail="Требуется авторизация")
    return await _user_from_token(access_token, db)

def require_roles(allowed_roles: list[str]):
    def checker(user: User = Depends(get_current_user_web)) -> User:
        if not user.role or user.role.name not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Доступ запрещен. Требуется роль: {', '.join(allowed_roles)}")
        return user
    return checker

require_admin = require_roles(["admin"])
require_doctor = require_roles(["doctor"])
require_admin_or_commander = require_roles(["admin", "commander"])
require_medical_staff = require_roles(["admin", "doctor"])