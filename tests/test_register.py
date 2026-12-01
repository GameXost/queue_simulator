import pytest

from app.models import Role, User

FORM = {
    "full_name": "Иванов И. И.",
    "group_name": "М8О-314БВ-24",
    "email": "New@Mai.ru",
    "password": "password1",
    "password_repeat": "password1",
}


def test_register_creates_student_and_logs_in(client, db):
    response = client.post("/register", data=FORM, follow_redirects=False)

    assert response.status_code == 303
    user = db.query(User).filter_by(email="new@mai.ru").one()
    assert user.role == Role.student
    assert user.group_name == "М8О-314БВ-24"
    assert "Здравствуйте, Иванов И. И." in client.get("/").text


def test_registered_user_can_log_in_again(client):
    client.post("/register", data=FORM)
    client.post("/logout")

    response = client.post("/login", data={"email": "new@mai.ru", "password": "password1"}, follow_redirects=False)

    assert response.status_code == 303


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"password_repeat": "password2"}, "Пароли не совпадают"),
        ({"password": "short", "password_repeat": "short"}, "не короче 8"),
        ({"full_name": "  "}, "Укажите ФИО"),
    ],
)
def test_register_validation(client, change, error):
    response = client.post("/register", data={**FORM, **change})

    assert response.status_code == 400
    assert error in response.text


def test_register_duplicate_email(client, make_user):
    make_user("new@mai.ru")

    response = client.post("/register", data=FORM)

    assert response.status_code == 400
    assert "уже есть" in response.text
