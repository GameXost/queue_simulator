from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import TZ

STATUS_LABELS = {
    "waiting": "ждёт",
    "checking": "сдаёт",
    "passed": "сдал",
    "failed": "не сдал",
    "postponed": "перенос",
    "cancelled": "вышел",
}

ROLE_LABELS = {"student": "студент", "teacher": "преподаватель", "admin": "администратор"}

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["hhmm"] = lambda dt: dt.astimezone(TZ).strftime("%H:%M")
templates.env.filters["day"] = lambda dt: dt.astimezone(TZ).strftime("%d.%m.%Y")
templates.env.globals["STATUS_LABELS"] = STATUS_LABELS
templates.env.globals["ROLE_LABELS"] = ROLE_LABELS


def now() -> datetime:
    return datetime.now(TZ)
