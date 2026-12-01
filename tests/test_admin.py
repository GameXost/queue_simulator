from app.models import Role
from conftest import log_in


def test_admin_page_only_for_admin(client, make_user):
    make_user(role=Role.teacher)
    log_in(client)
    assert client.get("/admin").status_code == 403


def test_admin_grants_and_revokes_teacher_access(client, db, make_user):
    make_user("admin@mai.ru", Role.admin)
    student = make_user("student@mai.ru")
    log_in(client, "admin@mai.ru")

    assert "student@mai.ru" in client.get("/admin").text

    client.post(f"/admin/users/{student.id}/teacher", data={"allowed": "true"})
    db.refresh(student)
    assert student.role == Role.teacher

    client.post(f"/admin/users/{student.id}/teacher", data={"allowed": "false"})
    db.refresh(student)
    assert student.role == Role.student


def test_admin_role_is_not_changed_from_page(client, db, make_user):
    admin = make_user("admin@mai.ru", Role.admin)
    log_in(client, "admin@mai.ru")

    page = client.post(f"/admin/users/{admin.id}/teacher", data={"allowed": "false"}).text

    db.refresh(admin)
    assert admin.role == Role.admin
    assert "только через app.cli" in page


def test_granted_teacher_can_create_session(client, db, make_user):
    make_user("admin@mai.ru", Role.admin)
    student = make_user("student@mai.ru")
    log_in(client, "admin@mai.ru")
    client.post(f"/admin/users/{student.id}/teacher", data={"allowed": "true"})
    client.post("/logout")

    log_in(client, "student@mai.ru")

    assert client.get("/sessions/new").status_code == 200
