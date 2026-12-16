import os
import sys
import re
import logging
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
from database import engine
from models import User, Role
from security import get_password_hash

logging.basicConfig(
    filename="admin_creation.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

USERNAME_RE = re.compile(r"[a-zA-Z0-9._-]{3,32}")
PWD_CHECKS = [
    (re.compile(r"[A-ZА-Я]"), "заглавная буква"),
    (re.compile(r"[a-zа-я]"), "строчная буква"),
    (re.compile(r"\d"), "цифра"),
    (re.compile(r"[!@#$%^&*()_\-+=\[\]{};:'\",.<>/?\\|`~]"), "спецсимвол"),
]


def validate_password(pwd: str) -> list[str]:
    errors = []
    if len(pwd) < 12:
        errors.append("минимум 12 символов")
    for pattern, name in PWD_CHECKS:
        if not pattern.search(pwd):
            errors.append(name)
    return errors


def get_or_create_admin_role() -> int:
    with Session(engine) as session, session.begin():
        role = session.execute(select(Role).where(Role.name == "admin")).scalar_one_or_none()
        if role is None:
            role = Role(name="admin")
            session.add(role)
            session.flush()
        return role.id


def create_admin() -> None:
    print("--- СОЗДАНИЕ АДМИНИСТРАТОРА ---")
    role_id = get_or_create_admin_role()

    username = input("Логин администратора: ").strip()
    if not USERNAME_RE.fullmatch(username):
        print("❌ Логин: 3–32 символа, только латиница/цифры/._-")
        return

    with Session(engine) as session:
        if session.execute(select(User).where(User.username == username)).scalar_one_or_none():
            print("❌ Пользователь с таким логином уже существует.")
            return

    full_name = input("ФИО администратора: ").strip()
    if not full_name:
        print("❌ ФИО обязательно.")
        return

    rank = input("Звание (необязательно): ").strip()

    position = input("Должность: ").strip()
    if not position:
        print("❌ Должность обязательна.")
        return

    password = input("Пароль (будет виден при вводе): ").strip()
    errors = validate_password(password)
    if errors:
        print("❌ Пароль слишком слабый. Не хватает:", ", ".join(errors))
        return

    password_confirm = input("Повторите пароль: ").strip()
    if password != password_confirm:
        print("❌ Пароли не совпадают.")
        return

    password_hash = get_password_hash(password)

    with Session(engine) as session, session.begin():
        session.add(User(
            username=username,
            password_hash=password_hash,
            full_name=full_name,
            rank=rank or None,
            position=position,
            role_id=role_id,
            is_active=True,
        ))

    logging.info("Создан администратор: %s (%s, %s)", username, full_name, position)
    print("✅ Администратор успешно создан.")


if __name__ == "__main__":
    create_admin()