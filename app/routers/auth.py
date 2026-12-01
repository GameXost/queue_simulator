from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.render import templates
from app.security import authenticate
from app.services import users

router = APIRouter(tags=["auth"])


@router.get("/login", name="login")
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html")


@router.post("/login")
def login(
    request: Request,
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Session = Depends(get_db),
):
    user = authenticate(db, email, password)
    if user is None:
        context = {"error": "Неверная почта или пароль", "email": email}
        return templates.TemplateResponse(request, "login.html", context, status_code=401)
    request.session["user_id"] = user.id
    return RedirectResponse(request.url_for("dashboard"), status_code=303)


@router.get("/register", name="register")
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {"form": {}})


@router.post("/register")
def register(
    request: Request,
    full_name: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    password_repeat: Annotated[str, Form()],
    group_name: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    try:
        if password != password_repeat:
            raise ValueError("Пароли не совпадают")
        user = users.register(db, full_name, email, password, group_name)
    except ValueError as error:
        context = {"error": str(error), "form": {"full_name": full_name, "email": email, "group_name": group_name}}
        return templates.TemplateResponse(request, "register.html", context, status_code=400)
    request.session["user_id"] = user.id
    return RedirectResponse(request.url_for("dashboard"), status_code=303)


@router.post("/logout", name="logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(request.url_for("login"), status_code=303)
