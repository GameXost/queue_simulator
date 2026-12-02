"""Очередь: запись, выход, отметки преподавателя, таблица с прогнозом."""
import logging
from datetime import UTC, datetime

from anyio import from_thread
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import EntryStatus, QueueEntry, QueueSession, User
from app.realtime import hub
from app.services.forecast import FINISHED, Slot, build_forecast
from app.services.sessions import lock_session

logger = logging.getLogger(__name__)

ACTIVE = (EntryStatus.waiting, EntryStatus.checking)
MAX_WORK_TITLE_LENGTH = 100


def get_active_entry(db: Session, session: QueueSession, user: User) -> QueueEntry | None:
    query = (
        select(QueueEntry)
        .where(QueueEntry.session_id == session.id, QueueEntry.user_id == user.id, QueueEntry.status.in_(ACTIVE))
        .execution_options(populate_existing=True)
    )
    return db.scalar(query)


def get_entry(db: Session, session: QueueSession, entry_id: int) -> QueueEntry | None:
    query = (
        select(QueueEntry)
        .where(QueueEntry.session_id == session.id, QueueEntry.id == entry_id)
        .execution_options(populate_existing=True)
    )
    return db.scalar(query)


def _lock_entry(db: Session, entry: QueueEntry) -> tuple[QueueSession, QueueEntry]:
    session = lock_session(db, entry.session_id)
    locked = get_entry(db, session, entry.id)
    if locked is None:
        raise ValueError("Запись не найдена")
    return session, locked


def _save_change(db: Session, code: str) -> None:
    db.commit()
    if hub.rooms.get(code):
        try:
            from_thread.run(hub.notify_changed, code)
        except Exception:
            logger.exception("Не удалось обновить очередь %s у подписчиков", code)


def join(db: Session, session: QueueSession, user: User, work_title: str) -> QueueEntry:
    work_title = work_title.strip()
    if not work_title:
        raise ValueError("Укажите название работы")
    if len(work_title) > MAX_WORK_TITLE_LENGTH:
        raise ValueError(f"Название работы должно быть не длиннее {MAX_WORK_TITLE_LENGTH} символов")

    session = lock_session(db, session.id)
    if not session.is_open:
        raise ValueError("Запись на сдачу закрыта")
    existing = get_active_entry(db, session, user)
    if existing is not None:
        db.commit()
        return existing

    entry = QueueEntry(
        session_id=session.id,
        user_id=user.id,
        work_title=work_title,
        status=EntryStatus.waiting,
        joined_at=datetime.now(UTC),
    )
    db.add(entry)
    _save_change(db, session.code)
    return entry


def leave(db: Session, session: QueueSession, user: User) -> None:
    session = lock_session(db, session.id)
    entry = get_active_entry(db, session, user)
    if entry is None:
        db.commit()
        return
    if entry.status == EntryStatus.checking:
        raise ValueError("Нельзя выйти из очереди во время проверки")

    entry.status = EntryStatus.cancelled
    entry.finished_at = datetime.now(UTC)
    _save_change(db, session.code)


def start_check(db: Session, entry: QueueEntry) -> None:
    session, entry = _lock_entry(db, entry)
    if entry.status == EntryStatus.checking:
        db.commit()
        return
    if entry.status != EntryStatus.waiting:
        raise ValueError("Начать проверку можно только для записи в очереди")
    checking_id = db.scalar(
        select(QueueEntry.id)
        .where(QueueEntry.session_id == session.id, QueueEntry.status == EntryStatus.checking)
        .limit(1)
    )
    if checking_id is not None:
        raise ValueError("Сначала завершите текущую проверку")

    entry.status = EntryStatus.checking
    entry.started_at = datetime.now(UTC)
    _save_change(db, session.code)


def finish(db: Session, entry: QueueEntry, status: EntryStatus) -> None:
    """status: passed / failed / postponed."""
    if status not in FINISHED:
        raise ValueError("Недопустимый результат проверки")

    session, entry = _lock_entry(db, entry)
    if entry.status == status:
        db.commit()
        return
    if entry.status != EntryStatus.checking:
        raise ValueError("Для отметки результата начните проверку")

    entry.status = status
    entry.finished_at = datetime.now(UTC)
    _save_change(db, session.code)


def table(db: Session, session: QueueSession, now: datetime) -> list[tuple[QueueEntry, Slot | None]]:
    """Записи сдачи в порядке очереди; у завершённых Slot = None."""
    query = (
        select(QueueEntry)
        .where(QueueEntry.session_id == session.id, QueueEntry.status != EntryStatus.cancelled)
        .options(selectinload(QueueEntry.user))
    )
    entries = list(db.scalars(query))
    by_id = {e.id: e for e in entries}
    slots = build_forecast(session, entries, now)
    in_queue = {s.entry_id for s in slots}
    done = sorted((e for e in entries if e.id not in in_queue), key=lambda e: e.finished_at or e.joined_at)
    return [(by_id[s.entry_id], s) for s in slots] + [(e, None) for e in done]
