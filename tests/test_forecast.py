from datetime import date, timedelta

from app.models import EntryStatus, QueueEntry, QueueSession
from app.services.forecast import Forecast, build_forecast, pace
from app.services.sessions import pair_bounds


def make_session():
    starts_at, ends_at = pair_bounds(date(2030, 3, 4), 2)
    return QueueSession(
        starts_at=starts_at, ends_at=ends_at, minutes_per_student=10, at_risk_minutes=20
    )


def make_entry(entry_id, joined_at, status=EntryStatus.waiting, **times):
    return QueueEntry(id=entry_id, status=status, joined_at=joined_at, **times)


def test_ten_entries_match_forecast_example():
    session = make_session()
    start = session.starts_at
    entries = [make_entry(index, start) for index in range(10, 0, -1)]

    slots = build_forecast(session, entries, start)

    assert [slot.entry_id for slot in slots] == list(range(1, 11))
    assert slots[0].expected_start == start
    assert slots[6].expected_end == session.ends_at - timedelta(minutes=20)
    assert slots[8].expected_end == session.ends_at
    assert [slot.forecast for slot in slots] == (
        [Forecast.will_pass] * 7 + [Forecast.at_risk] * 2 + [Forecast.wont_make]
    )


def test_pace_uses_median_from_third_finished_check():
    session = make_session()
    start = session.starts_at
    entries = [
        make_entry(index, start, status, started_at=start, finished_at=start + timedelta(minutes=minutes))
        for index, (status, minutes) in enumerate(
            ((EntryStatus.passed, 4), (EntryStatus.failed, 8), (EntryStatus.postponed, 15)), start=1
        )
    ]
    entries.append(
        make_entry(4, start, EntryStatus.cancelled, started_at=start, finished_at=start + timedelta(minutes=1))
    )

    assert pace(session, entries[1:]) == timedelta(minutes=10)
    assert pace(session, entries) == timedelta(minutes=8)


def test_current_check_precedes_waiting_and_overdue_check_uses_current_time():
    session = make_session()
    start = session.starts_at
    entries = [
        make_entry(1, start - timedelta(minutes=10)),
        make_entry(2, start - timedelta(minutes=20)),
        make_entry(3, start, EntryStatus.checking, started_at=start + timedelta(minutes=3)),
    ]

    slots = build_forecast(session, entries, start + timedelta(minutes=7))
    assert [slot.entry_id for slot in slots] == [3, 2, 1]
    assert slots[1].expected_start == start + timedelta(minutes=13)

    current_time = start + timedelta(minutes=20)
    slots = build_forecast(session, entries, current_time)
    assert slots[0].expected_end == current_time
    assert slots[1].expected_start == current_time
