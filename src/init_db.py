import sys
from pathlib import Path

_file = Path(__file__).resolve()
ROOT_DIR = _file.parent.parent
for p in (str(_file.parent), str(ROOT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from dotenv import load_dotenv
load_dotenv(dotenv_path=ROOT_DIR / ".env")

from sqlalchemy import select
from sqlalchemy.orm import Session

from database import Base, engine
from models import Role, AppSetting

BASE_ROLES = ["admin", "doctor", "commander"]
DEFAULT_SETTINGS = {
    "part_name": "Воинская часть",
}


def seed_roles() -> None:
    with Session(engine) as session, session.begin():
        existing = {r.name for r in session.execute(select(Role)).scalars()}
        for name in BASE_ROLES:
            if name not in existing:
                session.add(Role(name=name))
                print(f"  + создана роль: {name}")


def seed_settings() -> None:
    with Session(engine) as session, session.begin():
        existing = {s.key for s in session.execute(select(AppSetting)).scalars()}
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing:
                session.add(AppSetting(key=key, value=value))
                print(f"  + создана настройка: {key}")


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    print("✅ Таблицы созданы (или уже существовали).")
    seed_roles()
    print("✅ Базовые роли готовы.")
    seed_settings()
    print("✅ Базовые настройки готовы.")