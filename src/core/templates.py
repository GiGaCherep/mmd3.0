import logging
import threading
from typing import Optional

from fastapi import Request
from fastapi.templating import Jinja2Templates

from core.config import TEMPLATES_DIR

logger = logging.getLogger(__name__)

TEMPLATES = Jinja2Templates(directory=str(TEMPLATES_DIR))

_settings_lock = threading.Lock()
_settings_cache: Optional[dict[str, str]] = None


def get_app_settings(db=None) -> dict[str, str]:
    """Возвращает кэш настроек; при первом обращении читает из БД."""
    global _settings_cache
    with _settings_lock:
        if _settings_cache is not None:
            return _settings_cache

    from database import SessionLocal
    from models import AppSetting

    own_session = db is None
    session = db or SessionLocal()
    try:
        settings = {s.key: s.value for s in session.query(AppSetting).all()}
    except Exception:
        logger.exception("Failed to load app_settings")
        settings = {}
    finally:
        if own_session:
            session.close()

    with _settings_lock:
        _settings_cache = settings
    return settings


def invalidate_app_settings() -> None:
    """Сброс кэша — вызывать после сохранения настроек в админке."""
    global _settings_cache
    with _settings_lock:
        _settings_cache = None


def render(template: str, request: Request, **context):
    # Ключ app_settings зарезервирован — переданное роутером значение игнорируем
    context["app_settings"] = get_app_settings(db=context.get("db"))
    return TEMPLATES.TemplateResponse(request=request, name=template, context=context)