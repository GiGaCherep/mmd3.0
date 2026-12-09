from fastapi import Request
from fastapi.templating import Jinja2Templates
from core.config import TEMPLATES_DIR

TEMPLATES = Jinja2Templates(directory=str(TEMPLATES_DIR))

def render(template: str, request: Request, **context):
    from database import SessionLocal
    from models import AppSetting
    db = context.get("db")
    close_db = False
    if not db:
        db = SessionLocal()
        close_db = True
    try:
        settings_db = db.query(AppSetting).all()
        app_settings = {s.key: s.value for s in settings_db}
    except Exception:
        app_settings = {}
    finally:
        if close_db: db.close()
    context["app_settings"] = app_settings
    return TEMPLATES.TemplateResponse(request=request, name=template, context=context)