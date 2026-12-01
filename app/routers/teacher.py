from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.render import now, templates
from app.security import current_teacher, current_user
from app.services import queue, sessions

router = APIRouter(tags=["teacher"])


@router.get("/", name="dashboard")
def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.can_teach:
        return templates.TemplateResponse(request, "student/home.html", {"user": user})
    context = {"user": user, "sessions": sessions.list_for_teacher(db, user)}
    return templates.TemplateResponse(request, "teacher/dashboard.html", context)


@router.get("/sessions/new", name="session_new")
def new_session_form(request: Request, user: User = Depends(current_teacher)):
    form = {"day": now().date().isoformat(), "pair": 2, "minutes_per_student": 10}
    context = {"user": user, "pairs": sessions.PAIRS, "form": form}
    return templates.TemplateResponse(request, "teacher/session_new.html", context)


@router.post("/sessions/new")
def create_session(
    request: Request,
    title: Annotated[str, Form()],
    day: Annotated[date, Form()],
    pair: Annotated[int, Form()],
    minutes_per_student: Annotated[int, Form()],
    user: User = Depends(current_teacher),
    db: Session = Depends(get_db),
):
    try:
        starts_at, ends_at = sessions.pair_bounds(day, pair)
        session = sessions.create_session(db, user, title, starts_at, ends_at, minutes_per_student)
    except ValueError as error:
        form = {"title": title, "day": day.isoformat(), "pair": pair, "minutes_per_student": minutes_per_student}
        context = {"user": user, "pairs": sessions.PAIRS, "form": form, "error": str(error)}
        return templates.TemplateResponse(request, "teacher/session_new.html", context, status_code=400)
    return RedirectResponse(request.url_for("session_manage", session_id=session.id), status_code=303)


@router.get("/sessions/{session_id}", name="session_manage")
def manage_session(
    request: Request, session_id: int, user: User = Depends(current_teacher), db: Session = Depends(get_db)
):
    session = sessions.get_for_teacher(db, user, session_id)
    if session is None:
        raise HTTPException(404)
    context = {
        "user": user,
        "session": session,
        "rows": queue.table(db, session, now()),
        "link": request.url_for("student_queue", code=session.code),
    }
    return templates.TemplateResponse(request, "teacher/session_manage.html", context)
