from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.render import now, templates
from app.services import queue, sessions

router = APIRouter(prefix="/s", tags=["student"])


@router.get("/{code}", name="student_queue")
def queue_page(request: Request, code: str, db: Session = Depends(get_db)):
    session = sessions.get_by_code(db, code)
    if session is None:
        raise HTTPException(404)
    context = {"session": session, "rows": queue.table(db, session, now())}
    return templates.TemplateResponse(request, "student/queue.html", context)
