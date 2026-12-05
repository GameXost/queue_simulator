from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.render import templates
from app.security import authenticate
from app.services import sessions, users

router = APIRouter(tags=["auth"])


def _queue_code(queue_code: str | None = None) -> str | None:
    if queue_code and len(queue_code) == sessions.CODE_LENGTH and set(queue_code) <= set(sessions.CODE_ALPHABET):
        return queue_code
    return None


def _sign_in(request: Request, user_id: int, queue_code: str | None) -> RedirectResponse:
    request.session["user_id"] = user_id
    target = request.url_for("dashboard")
    if queue_code:
        target = request.url_for("student_queue", code=queue_code)
    return RedirectResponse(target, status_code=303)


@router.get("/login", name="login")
def login_page(request: Request, queue_code: str | None = Depends(_queue_code)):
    return templates.TemplateResponse(request, "login.html", {"queue_code": queue_code})


@router.post("/login")
def login(
    request: Request,
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Session = Depends(get_db),
    queue_code: str | None = Depends(_queue_code),
):
    user = authenticate(db, email, password)
    if user is None:
        context = {"error": "Неверная почта или пароль", "email": email, "queue_code": queue_code}
        return templates.TemplateResponse(request, "login.html", context, status_code=401)
    return _sign_in(request, user.id, queue_code)


@router.get("/register", name="register")
def register_page(request: Request, queue_code: str | None = Depends(_queue_code)):
    return templates.TemplateResponse(request, "register.html", {"form": {}, "queue_code": queue_code})


@router.post("/register")
def register(
    request: Request,
    full_name: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    password_repeat: Annotated[str, Form()],
    group_name: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
    queue_code: str | None = Depends(_queue_code),
):
    try:
        if password != password_repeat:
            raise ValueError("Пароли не совпадают")
        user = users.register(db, full_name, email, password, group_name)
    except ValueError as error:
        context = {
            "error": str(error),
            "form": {"full_name": full_name, "email": email, "group_name": group_name},
            "queue_code": queue_code,
        }
        return templates.TemplateResponse(request, "register.html", context, status_code=400)
    return _sign_in(request, user.id, queue_code)


@router.post("/logout", name="logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(request.url_for("login"), status_code=303)
