"""Пользователи: регистрация, выдача и снятие доступа преподавателя."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.security import hash_password, normalize_email

MIN_PASSWORD_LENGTH = 8


def register(db: Session, full_name: str, email: str, password: str, group_name: str = "") -> User:
    full_name = full_name.strip()
    email = normalize_email(email)
    if not full_name:
        raise ValueError("Укажите ФИО")
    if "@" not in email:
        raise ValueError("Неверная почта")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Пароль — не короче {MIN_PASSWORD_LENGTH} символов")
    if get_by_email(db, email):
        raise ValueError(f"Пользователь с почтой {email} уже есть")
    user = User(full_name=full_name, email=email, group_name=group_name.strip() or None, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.role.desc(), User.full_name)))


def set_teacher_access(db: Session, user: User, allowed: bool) -> None:
    if user.role == Role.admin:
        raise ValueError("Роль администратора меняется только через app.cli")
    user.role = Role.teacher if allowed else Role.student
    db.commit()


def make_admin(db: Session, user: User) -> None:
    user.role = Role.admin
    db.commit()
