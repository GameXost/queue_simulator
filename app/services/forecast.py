import enum
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from app.models import EntryStatus, QueueEntry, QueueSession

FINISHED = (EntryStatus.passed, EntryStatus.failed, EntryStatus.postponed)
MIN_FINISHED_FOR_PACE = 3


class Forecast(str, enum.Enum):
    will_pass = "сдаст"
    at_risk = "под вопросом"
    wont_make = "не успеет"


@dataclass
class Slot:
    entry_id: int
    position: int
    expected_start: datetime
    expected_end: datetime
    forecast: Forecast


def pace(session: QueueSession, entries: list[QueueEntry]) -> timedelta:
    durations = [
        e.finished_at - e.started_at
        for e in entries
        if e.status in FINISHED and e.started_at and e.finished_at
    ]
    if len(durations) < MIN_FINISHED_FOR_PACE:
        return timedelta(minutes=session.minutes_per_student)
    return median(durations)


def queue_order(entries: list[QueueEntry]) -> list[QueueEntry]:
    checking = [e for e in entries if e.status == EntryStatus.checking]
    waiting = [e for e in entries if e.status == EntryStatus.waiting]
    checking.sort(key=lambda e: (e.started_at, e.id))
    waiting.sort(key=lambda e: (e.joined_at, e.id))
    return checking + waiting


def classify(session: QueueSession, end: datetime) -> Forecast:
    if end <= session.ends_at - timedelta(minutes=session.at_risk_minutes):
        return Forecast.will_pass
    if end <= session.ends_at:
        return Forecast.at_risk
    return Forecast.wont_make


def build_forecast(session: QueueSession, entries: list[QueueEntry], now: datetime) -> list[Slot]:
    step = pace(session, entries)
    cursor = max(session.starts_at, now)
    slots = []
    for position, entry in enumerate(queue_order(entries), start=1):
        if entry.status == EntryStatus.checking:
            start = entry.started_at
            end = max(start + step, now)
            cursor = max(cursor, end)
        else:
            start = cursor
            end = start + step
            cursor = end
        slots.append(Slot(entry.id, position, start,
                     end, classify(session, end)))
    return slots
