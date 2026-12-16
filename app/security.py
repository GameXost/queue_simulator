"""Пароли, cookie-сессия, проверка роли."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User

hasher = PasswordHasher()


class LoginRequired(Exception):
    """Перехватывается в main.py и превращается в редирект на /login."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise LoginRequired
    return user


def current_student(user: User = Depends(current_user)) -> User:
    if user.role != Role.student:
        raise HTTPException(403, "Только для студентов")
    return user


def current_teacher(user: User = Depends(current_user)) -> User:
    if not user.can_teach:
        raise HTTPException(403, "Нужен доступ преподавателя — его выдаёт администратор")
    return user


def current_admin(user: User = Depends(current_user)) -> User:
    if user.role != Role.admin:
        raise HTTPException(403, "Только для администратора")
    return user
