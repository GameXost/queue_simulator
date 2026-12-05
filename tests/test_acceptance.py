import re
import socket
from datetime import date, datetime, timedelta
from threading import Thread
from time import monotonic, sleep

import httpx
import pytest
import uvicorn
from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from app import db
from app.main import app
from app.models import QueueSession, Role, User
from app.routers import student, teacher, ws
from app.services import queue, sessions, users


@pytest.fixture
def live_site(engine, monkeypatch):
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionLocal", factory)
    monkeypatch.setattr(ws, "SessionLocal", factory)
    with factory() as session:
        user = users.register(session, "Преподаватель", "teacher@acceptance.test", "test-pass")
        user.role = Role.teacher
        session.commit()
        teacher_id = user.id

    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
    server = uvicorn.Server(config)
    with socket.socket() as listener:
        listener.bind((config.host, config.port))
        host, port = listener.getsockname()
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while thread.is_alive() and not server.started and monotonic() < deadline:
                sleep(0.01)
            assert server.started, "Тестовый сервер не запустился"
            yield f"http://{host}:{port}", f"ws://{host}:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive(), "Тестовый сервер не остановился"
    with factory.begin() as session:
        session.execute(delete(QueueSession).where(QueueSession.teacher_id == teacher_id))
        session.execute(delete(User).where(User.email.endswith("@acceptance.test")))


def assert_changed(*viewers):
    for viewer in viewers:
        assert viewer.recv(timeout=5) == "changed"


def test_ten_students_see_forecast_change_live(live_site, monkeypatch):
    http_url, ws_url = live_site
    starts_at, _ = sessions.pair_bounds(date(2030, 3, 4), 2)
    clock = starts_at

    class QueueClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz)

    monkeypatch.setattr(queue, "datetime", QueueClock)
    monkeypatch.setattr(student, "now", lambda: clock)
    monkeypatch.setattr(teacher, "now", lambda: clock)

    with (
        httpx.Client(base_url=http_url, trust_env=False, timeout=5) as teacher_http,
        httpx.Client(base_url=http_url, trust_env=False, timeout=5) as student_http,
        httpx.Client(base_url=http_url, trust_env=False, timeout=5) as guest_http,
    ):
        credentials = {"email": "teacher@acceptance.test", "password": "test-pass"}
        assert teacher_http.post("/login", data=credentials).status_code == 303
        created = teacher_http.post(
            "/sessions/new",
            data={"title": "Сдача ООП", "day": "2030-03-04", "pair": 2, "minutes_per_student": 10},
        )
        assert created.status_code == 303
        management = created.headers["location"]
        page = teacher_http.get(management)
        assert page.status_code == 200
        code = re.search(r"/s/([a-z2-9]{6})", page.text).group(1)
        public_queue = f"/s/{code}"
        public_table = f"{public_queue}/table"
        socket_url = f"{ws_url}/ws/s/{code}"

        with pytest.raises(InvalidStatus):
            with connect(f"{ws_url}/ws/s/missing", open_timeout=5):
                pytest.fail("Сокет для несуществующей очереди принят")

        with connect(socket_url, open_timeout=5) as viewer_a, connect(socket_url, open_timeout=5) as viewer_b:
            assert "В очереди пока никого нет" in guest_http.get(public_table).text
            for index in range(1, 11):
                registration = student_http.post(
                    "/register", params={"queue_code": code},
                    data={
                        "full_name": f"Студент {index}", "group_name": "М8О-314",
                        "email": f"student-{index}@acceptance.test", "password": "test-pass", "password_repeat": "test-pass",
                    },
                )
                assert registration.status_code == 303
                assert registration.headers["location"].endswith(public_queue)
                joined = student_http.post(f"{public_queue}/join", data={"work_title": f"Работа {index}"})
                assert joined.status_code == 303
                assert_changed(viewer_a, viewer_b)

            html = guest_http.get(public_table).text
            entries = re.findall(r'data-entry-id="(\d+)" data-entry-status="waiting"', html)
            assert len(entries) == 10
            assert html.count("pill will_pass") == 7
            assert html.count("pill at_risk") == 2
            assert html.count("pill wont_make") == 1
            assert "/entries/" not in html

            for action, entry_id in zip(("pass", "fail", "postpone"), entries[:3], strict=True):
                entry = f"{management}/entries/{entry_id}"
                assert teacher_http.post(f"{entry}/start").status_code == 303
                assert_changed(viewer_a, viewer_b)
                assert f'data-entry-id="{entry_id}" data-entry-status="checking"' in guest_http.get(public_table).text
                clock += timedelta(minutes=4)
                assert teacher_http.post(f"{entry}/{action}").status_code == 303
                assert_changed(viewer_a, viewer_b)

            updated = guest_http.get(public_table).text
            assert all(f'data-entry-status="{status}"' in updated for status in ("passed", "failed", "postponed"))
            assert updated.count("pill will_pass") == 7
            assert "pill at_risk" not in updated
            assert "pill wont_make" not in updated
            assert "Начать проверку" in teacher_http.get(f"{management}/table").text

            assert teacher_http.post(f"{management}/close").status_code == 303
            assert_changed(viewer_a, viewer_b)
            assert "Запись на сдачу закрыта" in guest_http.get(public_table).text
            assert student_http.post(f"{public_queue}/join", data={"work_title": "Ещё одна работа"}).status_code == 400
