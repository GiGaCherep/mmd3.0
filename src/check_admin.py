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
from sqlalchemy.orm import joinedload, Session

from database import engine
from models import User


def main() -> None:
    with Session(engine) as session:
        stmt = (
            select(User)
            .options(joinedload(User.role))
            .where(User.is_active.is_(True))
            .order_by(User.id)
        )
        users = session.execute(stmt).scalars().all()

        print(f"Всего активных пользователей: {len(users)}")
        if not users:
            print("⚠️ Активных пользователей нет. Запустите create_admin.py.")
            return

        admins = []
        for user in users:
            role_name = user.role.name if user.role else "N/A"
            if role_name == "admin":
                admins.append(user)
            print(
                f"- ID: {user.id}, "
                f"логин: {user.username}, "
                f"ФИО: {user.full_name or '—'}, "
                f"должность: {user.position or '—'}, "
                f"роль: {role_name}"
            )

        print()
        if not admins:
            print("⚠️ ВНИМАНИЕ: нет ни одного активного администратора! "
                  "Запустите create_admin.py.")
        else:
            print(f"✅ Активных администраторов: {len(admins)}")


if __name__ == "__main__":
    main()