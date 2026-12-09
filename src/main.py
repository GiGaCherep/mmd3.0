import sys
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path: sys.path.insert(0, str(SRC_DIR))

from core.config import STATIC_DIR, UPLOADS_DIR
from routers import auth, dashboard, documents, servicemen, medical, pharmacy, admin, api

app = FastAPI(title="Military Med Docs")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

@app.get("/favicon.ico", include_in_schema=False)
async def favicon(): return FileResponse(STATIC_DIR / "favicon.ico")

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
    uvicorn.run(app, host="127.0.0.1", port=8000)