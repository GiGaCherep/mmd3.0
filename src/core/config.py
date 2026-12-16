import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# --- НАСТРОЙКА ПУТЕЙ (работает и для .exe, и для запуска из исходников) ---
if getattr(sys, "frozen", False):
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

TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)

# Загрузка .env из папки приложения (рядом с exe или в корне проекта)
load_dotenv(dotenv_path=APP_DIR / ".env")

# Добавляем пути к проекту в sys.path, чтобы работали импорты core.*, routers.* и т.д.
for p in (str(ROOT_DIR), str(ROOT_DIR / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

# --- КОНСТАНТЫ ПРИЛОЖЕНИЯ ---
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}
MAX_FILE_SIZE = 20 * 1024 * 1024

# Сетевой запуск: по умолчанию слушаем все интерфейсы (доступ по локальной сети)
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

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