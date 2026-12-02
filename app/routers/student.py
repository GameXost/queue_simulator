from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import QueueSession, Role, User
from app.render import now, templates
from app.security import current_student, optional_user
from app.services import queue, sessions

router = APIRouter(prefix="/s", tags=["student"])


def _session_by_code(code: str, db: Session = Depends(get_db)) -> QueueSession:
    session = sessions.get_by_code(db, code)
    if session is None:
        raise HTTPException(404)
    return session


def _queue_context(db: Session, session: QueueSession, user: User | None) -> dict:
    is_student = user is not None and user.role == Role.student
    return {
        "session": session,
        "user": user,
        "is_student": is_student,
        "active_entry": queue.get_active_entry(db, session, user) if is_student else None,
        "rows": queue.table(db, session, now()),
        "can_manage": False,
        "max_work_title_length": queue.MAX_WORK_TITLE_LENGTH,
    }


@router.get("/{code}", name="student_queue")
def queue_page(
    request: Request,
    session: QueueSession = Depends(_session_by_code),
    user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "student/queue.html", _queue_context(db, session, user), headers={"Cache-Control": "no-store"}
    )


@router.get("/{code}/table", name="student_queue_table")
def queue_table(
    request: Request,
    session: QueueSession = Depends(_session_by_code),
    user: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "partials/student_queue.html", _queue_context(db, session, user), headers={"Cache-Control": "no-store"}
    )


@router.post("/{code}/join", name="student_queue_join")
def join_queue(
    request: Request,
    work_title: Annotated[str, Form()],
    user: User = Depends(current_student),
    session: QueueSession = Depends(_session_by_code),
    db: Session = Depends(get_db),
):
    try:
        queue.join(db, session, user, work_title)
    except ValueError as error:
        db.rollback()
        context = {**_queue_context(db, session, user),
                   "error": str(error), "work_title": work_title}
        return templates.TemplateResponse(request, "student/queue.html", context, status_code=400)
    return RedirectResponse(request.url_for("student_queue", code=session.code), status_code=303)


@router.post("/{code}/leave", name="student_queue_leave")
def leave_queue(
    request: Request,
    user: User = Depends(current_student),
    session: QueueSession = Depends(_session_by_code),
    db: Session = Depends(get_db),
):
    try:
        queue.leave(db, session, user)
    except ValueError as error:
        db.rollback()
        context = {**_queue_context(db, session, user), "error": str(error)}
        return templates.TemplateResponse(request, "student/queue.html", context, status_code=400)
    return RedirectResponse(request.url_for("student_queue", code=session.code), status_code=303)
