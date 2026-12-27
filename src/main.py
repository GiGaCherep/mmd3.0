import sys
from pathlib import Path
from contextlib import asynccontextmanager

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.config import STATIC_DIR, UPLOADS_DIR, APP_DIR
from routers import (
    auth, dashboard, documents, servicemen, medical,
    pharmacy, admin, api, profile, analytics, cdss
)

from database import engine, Base, SessionLocal
from models import Role, User
from security import get_password_hash


def init_app() -> None:
    print("Проверка базы данных...")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if not db.query(Role).first():
            db.add_all([Role(name="admin"), Role(name="doctor"), Role(name="commander")])
            db.commit()

        if not db.query(User).first():
            admin_role = db.query(Role).filter(Role.name == "admin").first()
            if admin_role:
                import secrets
                bootstrap_pass = secrets.token_urlsafe(16)
                db.add(User(
                    username="admin",
                    password_hash=get_password_hash(bootstrap_pass),
                    full_name="Администратор системы",
                    rank="",
                    position="Системный администратор",
                    role_id=admin_role.id,
                    is_active=True,
                ))
                db.commit()

                pw_file = APP_DIR / "ADMIN_PASSWORD.txt"
                try:
                    pw_file.write_text(
                        f"Логин: admin\nПароль: {bootstrap_pass}\n"
                        f"Смените пароль после первого входа и удалите этот файл.\n",
                        encoding="utf-8",
                    )
                except Exception:
                    pass

                print("=" * 60)
                print("Создан администратор по умолчанию!")
                print("Логин:  admin")
                print(f"Пароль: {bootstrap_pass}")
                print(f"Пароль также записан в: {pw_file}")
                print("ОБЯЗАТЕЛЬНО СМЕНИТЕ ПАРОЛЬ И УДАЛИТЕ ADMIN_PASSWORD.txt!")
                print("=" * 60)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_app()
    yield


app = FastAPI(title="Military Med Docs", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(STATIC_DIR / "favicon.ico")


@app.get("/apple-touch-icon.png", include_in_schema=False)
async def apple_touch_icon():
    return FileResponse(STATIC_DIR / "apple-touch-icon.png")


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
app.include_router(profile.router)
app.include_router(analytics.router)
app.include_router(cdss.router)


if __name__ == "__main__":
    import socket
    import webbrowser
    from threading import Timer
    import uvicorn
    from core.config import APP_HOST, APP_PORT

    def get_local_ip() -> str:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        except Exception:
            return "127.0.0.1"
        finally:
            s.close()

    local_ip = get_local_ip()

    print("\n" + "=" * 60)
    print("СЕРВЕР ЗАПУЩЕН — ДОСТУП ПО ЛОКАЛЬНОЙ СЕТИ ВКЛЮЧЁН")
    print(f"  На этом компьютере:  http://127.0.0.1:{APP_PORT}")
    print(f"  По локальной сети:   http://{local_ip}:{APP_PORT}")
    print(f"  Привязка (host):     {APP_HOST}:{APP_PORT}")
    print("=" * 60 + "\n")

    def open_browser():
        webbrowser.open_new(f"http://127.0.0.1:{APP_PORT}")

    Timer(2, open_browser).start()
    uvicorn.run(app, host=APP_HOST, port=APP_PORT)