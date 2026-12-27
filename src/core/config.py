import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# --- НАСТРОЙКА ПУТЕЙ (работает и для .exe, и для запуска из исходников) ---
IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    # PyInstaller: ресурсы распакованы во временную папку, данные — рядом с exe
    ROOT_DIR = Path(sys._MEIPASS)
    APP_DIR = Path(sys.executable).parent
else:
    # Запуск из кода: корень проекта — двумя уровнями выше (src/core/config.py)
    ROOT_DIR = Path(__file__).resolve().parent.parent.parent
    APP_DIR = ROOT_DIR

TEMPLATES_DIR = ROOT_DIR / "templates"
STATIC_DIR = ROOT_DIR / "static"
UPLOADS_DIR = APP_DIR / "uploads"

if IS_FROZEN:
    # В .exe шаблоны и статика должны быть уже упакованы. Если их нет —
    # явная ошибка на старте, чтобы не получить 500 TemplateNotFound позже.
    if not TEMPLATES_DIR.is_dir():
        raise RuntimeError(f"templates/ не упакованы в exe (ожидалось: {TEMPLATES_DIR})")
    if not STATIC_DIR.is_dir():
        raise RuntimeError(f"static/ не упакованы в exe (ожидалось: {STATIC_DIR})")
else:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)

# uploads всегда рядом с exe / в корне проекта
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Загрузка .env из папки приложения (рядом с exe или в корне проекта)
load_dotenv(dotenv_path=APP_DIR / ".env")

# Добавляем пути к проекту в sys.path, чтобы работали импорты core.*, routers.* и т.д.
for p in (str(ROOT_DIR), str(ROOT_DIR / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

# --- КОНСТАНТЫ ПРИЛОЖЕНИЯ ---
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}
MAX_FILE_SIZE = 20 * 1024 * 1024


def _parse_port(default: int = 8000) -> int:
    raw = (os.getenv("APP_PORT", str(default)) or "").strip()
    try:
        port = int(raw)
        return port if 1 <= port <= 65535 else default
    except ValueError:
        return default


# Сетевой запуск: по умолчанию слушаем все интерфейсы (доступ по локальной сети)
APP_HOST = (os.getenv("APP_HOST", "0.0.0.0") or "0.0.0.0").strip() or "0.0.0.0"
APP_PORT = _parse_port()

STATUS_LABELS = {
    "draft": "Черновик",
    "review": "На проверке",
    "approved": "Опубликован",
    "rejected": "Отклонён",
}

CLASSIFICATION_ACCESS = {
    "ДСП": {"admin", "doctor", "commander"},
    "Секретно": {"admin"},
    "Совершенно секретно": {"admin"},
}

TRANSITIONS = {
    ("draft", "review"): {"admin", "doctor", "commander"},
    ("review", "approved"): {"admin", "commander"},
    ("review", "rejected"): {"admin", "commander"},
    ("review", "draft"): {"admin", "commander"},
}