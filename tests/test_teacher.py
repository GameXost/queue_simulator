from datetime import date, datetime

from app.config import TZ
from app.models import EntryStatus, QueueSession, Role
from app.services import queue
from app.services.sessions import create_session, pair_bounds
from conftest import log_in


def test_dashboard_requires_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].endswith("/login")


def test_wrong_password(client, make_user):
    make_user()
    response = client.post("/login", data={"email": "t@mai.ru", "password": "nope"})
    assert response.status_code == 401
    assert "Неверная почта или пароль" in response.text


def test_teacher_creates_session(client, db, make_user):
    make_user(role=Role.teacher)
    assert log_in(client).status_code == 303
    assert "Мои сдачи" in client.get("/").text

    response = client.post(
        "/sessions/new",
        data={"title": "ООП", "day": "2030-03-04", "pair": "2", "minutes_per_student": "10"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    session = db.get(QueueSession, int(response.headers["location"].rsplit("/", 1)[1]))
    assert session.starts_at == datetime(2030, 3, 4, 10, 45, tzinfo=TZ)
    assert session.ends_at == datetime(2030, 3, 4, 12, 15, tzinfo=TZ)
    assert f"/s/{session.code}" in client.get(response.headers["location"]).text


def test_create_session_validation(client, make_user):
    make_user(role=Role.teacher)
    log_in(client)
    response = client.post(
        "/sessions/new", data={"title": "ООП", "day": "2030-03-04", "pair": "2", "minutes_per_student": "0"}
    )
    assert response.status_code == 400
    assert "от 1 до 90" in response.text


def test_student_cannot_create_session(client, make_user):
    make_user()
    log_in(client)
    assert "попросите администратора" in client.get("/").text
    assert client.get("/sessions/new").status_code == 403


def test_foreign_session_is_hidden(client, db, make_user):
    owner = make_user("owner@mai.ru", Role.teacher)
    session = create_session(db, owner, "ООП", *pair_bounds(date(2030, 3, 4), 2), 10)
    make_user(role=Role.teacher)
    log_in(client)
    assert client.get(f"/sessions/{session.id}").status_code == 404


def test_teacher_actions_are_scoped_to_own_session(client, db, make_user):
    teacher = make_user(role=Role.teacher)
    other_teacher = make_user("other@mai.ru", Role.teacher)
    student = make_user("student@mai.ru")
    bounds = pair_bounds(date(2030, 3, 4), 2)
    own = create_session(db, teacher, "Своя сдача", *bounds, 10)
    other = create_session(db, other_teacher, "Другая сдача", *bounds, 10)
    own_entry = queue.join(db, own, student, "ООП")
    other_entry = queue.join(db, other, student, "ООП")
    log_in(client)

    assert client.get(f"/sessions/{other.id}/table").status_code == 404
    assert client.post(f"/sessions/{other.id}/entries/{other_entry.id}/start").status_code == 404
    assert client.post(f"/sessions/{own.id}/entries/{other_entry.id}/start").status_code == 404
    assert client.post(f"/sessions/{own.id}/entries/{own_entry.id}/unknown").status_code == 404
    assert client.post(f"/sessions/{own.id}/entries/{own_entry.id}/pass").status_code == 409

    assert client.post(f"/sessions/{own.id}/entries/{own_entry.id}/start", follow_redirects=False).status_code == 303
    assert client.post(f"/sessions/{own.id}/entries/{own_entry.id}/postpone", follow_redirects=False).status_code == 303
    assert own_entry.status == EntryStatus.postponed
    assert other_entry.status == EntryStatus.waiting
