import sys
from pathlib import Path
from dotenv import load_dotenv

if getattr(sys, 'frozen', False):
    ROOT_DIR = Path(sys._MEIPASS)
    APP_DIR = Path(sys.executable).parent
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent.parent
    APP_DIR = ROOT_DIR

TEMPLATES_DIR = ROOT_DIR / "templates"
STATIC_DIR = ROOT_DIR / "static"
UPLOADS_DIR = APP_DIR / "uploads"

TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)

load_dotenv(dotenv_path=APP_DIR / ".env")

for p in (str(ROOT_DIR), str(ROOT_DIR / "src")):
    if p not in sys.path: sys.path.insert(0, p)

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}
MAX_FILE_SIZE = 20 * 1024 * 1024

STATUS_LABELS = {"draft": "Черновик", "review": "На проверке", "approved": "Опубликован", "rejected": "Отклонён"}
CLASSIFICATION_ACCESS = {"ДСП": {"admin", "doctor", "commander"}, "Секретно": {"admin"}, "Совершенно секретно": {"admin"}}
TRANSITIONS = {
    ("draft", "review"): {"admin", "doctor", "commander"},
    ("review", "approved"): {"admin", "commander"},
    ("review", "rejected"): {"admin", "commander"},
    ("review", "draft"): {"admin", "commander"},
}