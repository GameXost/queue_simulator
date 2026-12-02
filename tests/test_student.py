from datetime import date

import pytest

from app.models import EntryStatus, Role
from app.services import queue, sessions
from conftest import log_in


@pytest.fixture
def lab_session(db, make_user):
    teacher = make_user("teacher@mai.ru", Role.teacher)
    return sessions.create_session(db, teacher, "Сдача ООП", *sessions.pair_bounds(date(2030, 3, 4), 2), 10)


def test_public_queue_and_table(client, db, make_user, lab_session):
    student = make_user("student@mai.ru", full_name="Олег Крылов", group_name="М8О-314")
    queue.join(db, lab_session, student, "Лабораторная №1")
    url = f"/s/{lab_session.code}"

    page = client.get(url)
    table = client.get(f"{url}/table")
    assert page.status_code == table.status_code == 200
    assert "Сдача ООП" in page.text
    assert "live.js" in page.text
    for response in (page, table):
        assert "Олег Крылов" in response.text
        assert "М8О-314" in response.text
        assert "Лабораторная №1" in response.text
        assert "сдаст" in response.text
        assert "student@mai.ru" not in response.text
        assert "/entries/" not in response.text

    assert client.get("/s/missing").status_code == 404
    assert client.get("/s/missing/table").status_code == 404


def test_student_can_join_leave_and_rejoin(client, db, make_user, lab_session):
    student = make_user()
    url = f"/s/{lab_session.code}"
    assert client.post(f"{url}/join", data={"work_title": "ООП"}, follow_redirects=False).status_code == 303
    log_in(client)

    assert client.post(f"{url}/join", data={"work_title": "  "}).status_code == 400
    created = client.post(f"{url}/join", data={"work_title": "Лабораторная 1"}, follow_redirects=False)
    assert created.status_code == 303
    first = queue.get_active_entry(db, lab_session, student)
    assert first is not None and first.work_title == "Лабораторная 1"
    assert "Лабораторная 1" in client.get(f"{url}/table").text

    assert client.post(f"{url}/leave", follow_redirects=False).status_code == 303
    assert first.status == EntryStatus.cancelled
    assert "Лабораторная 1" not in client.get(f"{url}/table").text
    assert client.post(f"{url}/join", data={"work_title": "Лабораторная 2"}).status_code == 200
    assert queue.get_active_entry(db, lab_session, student).id != first.id


def test_teacher_cannot_join_as_student(client, lab_session):
    log_in(client, "teacher@mai.ru")
    response = client.post(f"/s/{lab_session.code}/join", data={"work_title": "ООП"})
    assert response.status_code == 403


def test_login_returns_to_queue(client, make_user, lab_session):
    make_user()
    data = {"email": "t@mai.ru", "password": "secret123"}
    guest_page = client.get(f"/s/{lab_session.code}")
    assert f"/login?queue_code={lab_session.code}" in guest_page.text

    signed_in = client.post("/login", params={"queue_code": lab_session.code}, data=data, follow_redirects=False)
    assert signed_in.status_code == 303
    assert signed_in.headers["location"].endswith(f"/s/{lab_session.code}")

    client.post("/logout")
    unsafe = client.post("/login", params={"queue_code": "https://example.com"}, data=data, follow_redirects=False)
    assert unsafe.headers["location"] == "http://testserver/"
