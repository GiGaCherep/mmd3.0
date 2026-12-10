import sys
import logging
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.config import STATIC_DIR, UPLOADS_DIR
from routers import auth, dashboard, documents, servicemen, medical, pharmacy, admin, api

# Импорты для автоинициализации БД
from database import engine, Base, SessionLocal
from models import Role, User
from security import get_password_hash

def init_app():
    """Создает таблицы и базового админа, если базы еще нет."""
    print("Проверка базы данных...")
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        # Проверяем роли
        if not db.query(Role).first():
            db.add_all([Role(name="admin"), Role(name="doctor"), Role(name="commander")])
            db.commit()
            
        # Проверяем админа
        if not db.query(User).first():
            admin_role = db.query(Role).filter(Role.name == "admin").first()
            if admin_role:
                default_pass = "Admin123456!"
                db.add(User(
                    username="admin", 
                    password_hash=get_password_hash(default_pass), 
                    role_id=admin_role.id, 
                    is_active=True
                ))
                db.commit()
                print("==========================================")
                print("Создан администратор по умолчанию!")
                print("Логин: admin")
                print(f"Пароль: {default_pass}")
                print("ОБЯЗАТЕЛЬНО СМЕНИТЕ ПАРОЛЬ ПОСЛЕ ВХОДА!")
                print("==========================================")
    finally:
        db.close()

app = FastAPI(title="Military Med Docs")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 401 and not request.url.path.startswith("/api/"):
        return RedirectResponse(url="/?message=Сессия+истекла.+Пожалуйста,+войдите+снова.", status_code=303)
    return await http_exception_handler(request, exc)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(documents.router)
app.include_router(servicemen.router)
app.include_router(medical.router)
app.include_router(pharmacy.router)
app.include_router(admin.router)
app.include_router(api.router)

if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import socket
    from threading import Timer

    # Инициализируем БД перед запуском
    init_app()

    def get_local_ip():
        """Получает локальный IP-адрес компьютера в сети."""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # Не устанавливает реальное соединение, но заставляет ОС выбрать правильный интерфейс
            s.connect(('8.8.8.8', 80))
            ip = s.getsockname()[0]
        except Exception:
            ip = '127.0.0.1'
        finally:
            s.close()
        return ip

    local_ip = get_local_ip()

    print("\n" + "="*50)
    print("СЕРВЕР ЗАПУЩЕН!")
    print(f"Локальный доступ (на этом ПК): http://127.0.0.1:8000")
    print(f"Доступ по локальной сети:      http://{local_ip}:8000")
    print("="*50 + "\n")
    print("Для остановки нажмите Ctrl+C\n")

    def open_browser():
        webbrowser.open_new("http://127.0.0.1:8000")

    # Таймер откроет браузер через 2 секунды после старта сервера
    Timer(2, open_browser).start()
    
    # ВАЖНО: host="0.0.0.0" разрешает подключения из сети
    uvicorn.run(app, host="0.0.0.0", port=8000)