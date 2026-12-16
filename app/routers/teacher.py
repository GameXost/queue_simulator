from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import EntryStatus, QueueSession, User
from app.render import now, templates
from app.security import current_teacher, current_user
from app.services import queue, sessions

router = APIRouter(tags=["teacher"])

RESULT_ACTIONS = {
    "pass": EntryStatus.passed,
    "fail": EntryStatus.failed,
    "postpone": EntryStatus.postponed,
}


@router.get("/", name="dashboard")
def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.can_teach:
        return templates.TemplateResponse(request, "student/home.html", {"user": user})
    context = {"user": user, "sessions": sessions.list_for_teacher(db, user)}
    return templates.TemplateResponse(request, "teacher/dashboard.html", context)


@router.get("/sessions/new", name="session_new")
def new_session_form(request: Request, user: User = Depends(current_teacher)):
    form = {"day": now().date().isoformat(), "pair": 2, "minutes_per_student": 10}
    context = {"user": user, "pairs": sessions.PAIRS, "max_title_length": sessions.MAX_TITLE_LENGTH, "form": form}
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
        context = {"user": user, "pairs": sessions.PAIRS, "max_title_length": sessions.MAX_TITLE_LENGTH, "form": form, "error": str(error)}
        return templates.TemplateResponse(request, "teacher/session_new.html", context, status_code=400)
    return RedirectResponse(request.url_for("session_manage", session_id=session.id), status_code=303)


def _owned_session(
    session_id: int,
    user: User = Depends(current_teacher),
    db: Session = Depends(get_db),
) -> QueueSession:
    session = sessions.get_for_teacher(db, user, session_id)
    if session is None:
        raise HTTPException(404)
    return session


def _manage_context(db: Session, session: QueueSession, user: User) -> dict[str, object]:
    return {
        "user": user,
        "session": session,
        "rows": queue.table(db, session, now()),
        "can_manage": True,
    }


def _manage_page(
    request: Request,
    db: Session,
    session: QueueSession,
    user: User,
    error: str = "",
    status_code: int = 200,
):
    context = _manage_context(db, session, user)
    context["link"] = request.url_for("student_queue", code=session.code)
    context["error"] = error
    return templates.TemplateResponse(
        request, "teacher/session_manage.html", context, status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/sessions/{session_id}", name="session_manage")
def manage_session(
    request: Request,
    session: QueueSession = Depends(_owned_session),
    user: User = Depends(current_teacher),
    db: Session = Depends(get_db),
):
    return _manage_page(request, db, session, user)


@router.get("/sessions/{session_id}/table", name="session_manage_fragment")
def manage_fragment(
    request: Request,
    session: QueueSession = Depends(_owned_session),
    user: User = Depends(current_teacher),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "partials/session_manage_live.html", _manage_context(db, session, user),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/sessions/{session_id}/entries/{entry_id}/{action}", name="session_entry_action")
def entry_action(
    request: Request,
    entry_id: int,
    action: str,
    session: QueueSession = Depends(_owned_session),
    user: User = Depends(current_teacher),
    db: Session = Depends(get_db),
):
    result = RESULT_ACTIONS.get(action)
    if action != "start" and result is None:
        raise HTTPException(404)

    entry = queue.get_entry(db, session, entry_id)
    if entry is None:
        raise HTTPException(404)
    try:
        if result is None:
            queue.start_check(db, entry)
        else:
            queue.finish(db, entry, result)
    except ValueError as error:
        db.rollback()
        return _manage_page(request, db, session, user, error=str(error), status_code=409)
    return RedirectResponse(request.url_for("session_manage", session_id=session.id), status_code=303)


@router.post("/sessions/{session_id}/close", name="session_close")
def close_signup(
    request: Request,
    session: QueueSession = Depends(_owned_session),
    db: Session = Depends(get_db),
):
    sessions.close_session(db, session)
    return RedirectResponse(request.url_for("session_manage", session_id=session.id), status_code=303)
