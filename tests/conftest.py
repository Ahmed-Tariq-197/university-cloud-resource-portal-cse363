"""Pytest fixtures.

These tests run against a REAL PostgreSQL database (the same engine used in
production). Set TEST_DATABASE_URL to a disposable test database, e.g.:
  postgresql+psycopg2://portal:devtest@127.0.0.1:5439/cloud_portal_test
Start the test container on port 5439 as shown in docs/TESTING.md (the
Compose db service does not publish a host port).
The schema (including the booking exclusion constraint) is rebuilt from the
SQLAlchemy models before every test for isolation.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

DB_URL = os.environ.get("TEST_DATABASE_URL")
if not DB_URL:
    pytest.skip("TEST_DATABASE_URL is not set; PostgreSQL is required for these tests.", allow_module_level=True)

# Names that must never be targeted by the destructive fixtures below.
_PRODUCTION_HOST_MARKERS = ("rds.amazonaws.com", "production", "prod-db")


def assert_test_database(url: str) -> None:
    """Refuse destructive fixture operations (DROP SCHEMA) unless the target
    is EXPLICITLY a disposable test database:

    * the database NAME must end with '_test' (e.g. cloud_portal_test);
    * the HOST must not look like a managed/production endpoint.

    Raises RuntimeError BEFORE any statement is executed.
    """
    parsed = make_url(url)
    name = (parsed.database or "").lower()
    host = (parsed.host or "").lower()
    if not name.endswith("_test"):
        raise RuntimeError(
            "TEST_DATABASE_URL must point at a disposable test database whose "
            f"name ends with '_test' (got {name!r}); refusing to run DROP SCHEMA."
        )
    for marker in _PRODUCTION_HOST_MARKERS:
        if marker in host:
            raise RuntimeError(
                f"TEST_DATABASE_URL host looks production-like ({host!r}); refusing destructive test setup."
            )


# Guard runs at collection time: misconfiguration aborts the whole session
# before a single fixture touches the database.
assert_test_database(DB_URL)

ADMIN_PASSWORD = "Admin-Test-2026"
STUDENT_PASSWORD = "Student-Test-2026"


class TestConfig:
    SQLALCHEMY_DATABASE_URI = DB_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret"
    STORAGE_BACKEND = "local"
    TESTING = True
    MAX_UPLOAD_BYTES = 5 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"pdf", "txt", "csv", "png", "jpg"}
    PRESIGNED_URL_TTL_SECONDS = 300
    LOCAL_STORAGE_DIR = "test-uploads"


@pytest.fixture(scope="session")
def app():
    from app import create_app

    return create_app(TestConfig)


@pytest.fixture(autouse=True)
def _fresh_db(app):
    """Every test starts from an empty, correctly-constrained schema,
    regardless of fixture request order."""
    from app.extensions import db

    with app.app_context():
        db.session.execute(text("DROP SCHEMA public CASCADE"))
        db.session.execute(text("CREATE SCHEMA public"))
        db.session.execute(text("CREATE EXTENSION btree_gist"))
        db.session.commit()
        db.create_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def users(app):
    """Create admin + two students + test servers directly in the DB."""
    from app.extensions import db
    from app.models import Server, User

    with app.app_context():
        admin = User(name="Test Admin", email="admin@example.edu", role="admin")
        admin.set_password(ADMIN_PASSWORD)
        s1 = User(name="Alice", email="alice@example.edu", role="student")
        s1.set_password(STUDENT_PASSWORD)
        s2 = User(name="Bob", email="bob@example.edu", role="student")
        s2.set_password(STUDENT_PASSWORD)
        db.session.add_all([admin, s1, s2])
        for i in range(1, 4):
            db.session.add(Server(
                name=f"test-srv-{i}", cpu_cores=4, ram_gb=16, storage_gb=100,
                operating_system="Ubuntu 22.04", description="test", status="available",
            ))
        db.session.add(Server(
            name="test-maint", cpu_cores=2, ram_gb=8, storage_gb=50,
            operating_system="Debian 12", description="maintenance node", status="maintenance",
        ))
        db.session.commit()
        return {"admin": admin.id, "alice": s1.id, "bob": s2.id}


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def utcday(offset_days=1, hour=9):
    """Return a UTC datetime relative to today's UTC midnight.

    Booking tests must use future windows because the service now rejects a
    start time earlier than the current UTC time. The base is recomputed for
    every call, so the helper stays valid whenever the suite is run.
    """
    now = datetime.now(timezone.utc)
    base = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return base + timedelta(days=offset_days, hours=hour)
