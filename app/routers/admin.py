from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.render import templates
from app.security import current_admin
from app.services import users

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("", name="admin_users")
def users_page(request: Request, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    context = {"user": admin, "users": users.list_users(db), "error": request.query_params.get("error")}
    return templates.TemplateResponse(request, "admin/users.html", context)


@router.post("/users/{user_id}/teacher", name="admin_teacher_access")
def teacher_access(
    request: Request,
    user_id: int,
    allowed: Annotated[bool, Form()],
    admin: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404)
    url = request.url_for("admin_users")
    try:
        users.set_teacher_access(db, target, allowed)
    except ValueError as error:
        return RedirectResponse(url.include_query_params(error=str(error)), status_code=303)
    return RedirectResponse(url, status_code=303)
