from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models import EntryStatus, QueueEntry, QueueSession, Role, User
from app.services import queue, sessions


@pytest.fixture
def queue_session(db, make_user):
    teacher = make_user("queue-teacher@mai.ru", Role.teacher)
    return sessions.create_session(db, teacher, "ООП", *sessions.pair_bounds(date(2030, 3, 4), 2), 10)


def test_repeat_join_and_rejoin_after_leaving(db, make_user, queue_session):
    student = make_user()
    first = queue.join(db, queue_session, student, "  Лабораторная №1  ")
    second = queue.join(db, queue_session, make_user("second@mai.ru"), "Лабораторная №2")

    repeated = queue.join(db, queue_session, student, "Изменённое название")
    assert repeated.id == first.id
    assert repeated.work_title == "Лабораторная №1"
    rows = queue.table(db, queue_session, queue_session.starts_at)
    assert [entry.id for entry, _ in rows] == [first.id, second.id]

    queue.leave(db, queue_session, student)
    queue.leave(db, queue_session, student)
    db.refresh(first)
    assert first.status == EntryStatus.cancelled
    assert first.finished_at is not None
    assert queue.get_active_entry(db, queue_session, student) is None

    rejoined = queue.join(db, queue_session, student, "Лабораторная №3")
    assert rejoined.id != first.id
    rows = queue.table(db, queue_session, queue_session.starts_at)
    assert [entry.id for entry, _ in rows] == [second.id, rejoined.id]


@pytest.mark.parametrize("result", [EntryStatus.passed, EntryStatus.failed, EntryStatus.postponed])
def test_check_timestamps_and_result_survive_retries(db, make_user, queue_session, result):
    student = make_user()
    entry = queue.join(db, queue_session, student, "ООП")

    queue.start_check(db, entry)
    started_at = entry.started_at
    queue.start_check(db, entry)
    assert entry.status == EntryStatus.checking
    assert entry.started_at == started_at
    assert started_at is not None

    queue.finish(db, entry, result)
    finished_at = entry.finished_at
    queue.finish(db, entry, result)
    db.refresh(entry)
    assert entry.status == result
    assert entry.started_at == started_at
    assert entry.finished_at == finished_at
    assert finished_at is not None and finished_at >= started_at
    assert queue.table(db, queue_session, queue_session.starts_at) == [(entry, None)]
    assert queue.join(db, queue_session, student, "Следующая работа").id != entry.id


def test_invalid_transitions_keep_entries_unchanged(db, make_user, queue_session):
    student = make_user()
    first = queue.join(db, queue_session, student, "Лабораторная №1")
    second = queue.join(db, queue_session, make_user("second@mai.ru"), "Лабораторная №2")

    with pytest.raises(ValueError):
        queue.finish(db, second, EntryStatus.passed)

    queue.start_check(db, first)
    with pytest.raises(ValueError):
        queue.start_check(db, second)
    with pytest.raises(ValueError):
        queue.leave(db, queue_session, student)
    with pytest.raises(ValueError):
        queue.finish(db, first, EntryStatus.cancelled)

    queue.finish(db, first, EntryStatus.passed)
    with pytest.raises(ValueError):
        queue.finish(db, first, EntryStatus.failed)
    assert first.status == EntryStatus.passed
    assert second.status == EntryStatus.waiting


def test_join_rejects_invalid_title_and_closed_session(db, make_user, queue_session):
    student = make_user()
    for title in ("  ", "x" * 101):
        with pytest.raises(ValueError):
            queue.join(db, queue_session, student, title)

    sessions.close_session(db, queue_session)
    with pytest.raises(ValueError):
        queue.join(db, queue_session, student, "ООП")

    assert queue.get_active_entry(db, queue_session, student) is None


def test_entry_lookup_and_leave_are_scoped_to_session(db, make_user, queue_session):
    student = make_user()
    other_session = sessions.create_session(
        db, queue_session.teacher, "Алгоритмы", *sessions.pair_bounds(date(2030, 3, 4), 3), 10
    )
    entry = queue.join(db, queue_session, student, "ООП")
    other_entry = queue.join(db, other_session, student, "Алгоритмы")

    assert queue.get_entry(db, queue_session, entry.id) == entry
    assert queue.get_entry(db, other_session, entry.id) is None
    queue.leave(db, queue_session, student)
    assert queue.get_active_entry(db, other_session, student) == other_entry


def test_two_concurrent_joins_return_the_same_entry(engine):
    with Session(engine, expire_on_commit=False) as db:
        teacher = User(
            full_name="Преподаватель", email="parallel-teacher@mai.ru", password_hash="unused", role=Role.teacher
        )
        student = User(full_name="Студент", email="parallel-student@mai.ru", password_hash="unused")
        db.add_all([teacher, student])
        session = sessions.create_session(db, teacher, "ООП", *sessions.pair_bounds(date(2030, 3, 4), 2), 10)
        teacher_id, student_id, session_id = teacher.id, student.id, session.id

    ready = Barrier(2, timeout=10)

    def join():
        with Session(engine, expire_on_commit=False) as db:
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            session = db.get(QueueSession, session_id)
            student = db.get(User, student_id)
            ready.wait()
            return queue.join(db, session, student, "ООП").id

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(join)
            second = executor.submit(join)
            assert first.result() == second.result()
        with Session(engine) as db:
            entries = db.scalars(select(QueueEntry).where(QueueEntry.session_id == session_id)).all()
            assert len(entries) == 1
    finally:
        with Session(engine) as db:
            db.execute(delete(QueueSession).where(QueueSession.id == session_id))
            db.execute(delete(User).where(User.id.in_((teacher_id, student_id))))
            db.commit()
