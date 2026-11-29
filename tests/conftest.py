import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db import Base, get_db
from app.main import app
from app.models import Role
from app.services import users

TEST_DATABASE_URL = make_url(
    os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://queue:queue@localhost:5432/queue_test")
)


@pytest.fixture(scope="session")
def engine():
    admin = create_engine(TEST_DATABASE_URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DATABASE_URL.database})
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{TEST_DATABASE_URL.database}"'))
    except OperationalError:
        pytest.skip("PostgreSQL недоступен — docker compose up -d db")
    finally:
        admin.dispose()
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        yield session
        session.close()
        outer.rollback()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(db):
    def make(email="t@mai.ru", role=Role.student, full_name="Крылов С. С.", group_name=""):
        user = users.register(db, full_name, email, "secret123", group_name)
        user.role = role
        db.commit()
        return user

    return make


def log_in(client, email="t@mai.ru"):
    return client.post("/login", data={"email": email, "password": "secret123"}, follow_redirects=False)
