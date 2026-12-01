"""Tests run against a real Postgres database (TEST_DATABASE_URL, e.g. the `insights_test`
database on the docker-compose `db` service). The database is created if missing, its schema is
rebuilt through the Alembic migrations once per session, and tables are truncated per test."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import bcrypt
import pytest
from cryptography.fernet import Fernet

from app.config import normalize_database_url

_TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not _TEST_URL:
    raise RuntimeError("Set TEST_DATABASE_URL (docker compose sets it for the api service)")
# Must happen before anything imports app.db (the engine is built from DATABASE_URL at import).
os.environ["DATABASE_URL"] = _TEST_URL
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ["ACCELQ_CLIENT"] = "mock"
os.environ["ENABLE_SCHEDULER"] = "false"
# Auth: a known test login (low bcrypt cost keeps the suite fast).
TEST_USERNAME, TEST_PASSWORD = "tester", "correct horse battery staple"
os.environ["APP_USERNAME"] = TEST_USERNAME
os.environ["APP_PASSWORD_HASH"] = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
os.environ["JWT_SECRET"] = "test-jwt-secret-" + "x" * 40
os.environ["ADMIN_TOKEN"] = "test-admin-token"
os.environ["APP_ENV"] = "development"
os.environ["FRONTEND_ORIGINS"] = "http://localhost:5173"

from alembic import command  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.cache import cache_clear  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import AppSettings, Project, Tenant  # noqa: E402
from app.security import encrypt  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    url = make_url(normalize_database_url(_TEST_URL or ""))
    if not (url.database or "").endswith("_test"):
        raise RuntimeError(f"Refusing to run tests against {url.database!r}: name must end with '_test'")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": url.database}).scalar():
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    yield
    engine.dispose()


@pytest.fixture
def db() -> Iterator[Session]:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def make_tenant(db: Session, *, is_demo: bool = False, codes: tuple[str, ...] = ("PAY",), timezone: str = "UTC") -> Tenant:
    tenant = Tenant(
        name="Demo Co" if is_demo else "Test Co",
        accelq_base_url="https://accelq.test",
        accelq_api_key_encrypted=encrypt("secret-key"),
        accelq_user_id="svc@test",
        timezone=timezone,
        is_active=True,
        is_demo=is_demo,
    )
    db.add(tenant)
    db.flush()
    db.add(AppSettings(tenant_id=tenant.id, build_version_param_key="buildVersion"))
    for code in codes:
        db.add(Project(tenant_id=tenant.id, project_code=code, name=f"Project {code}"))
    db.commit()
    return tenant


@pytest.fixture
def tenant(db: Session) -> Tenant:
    return make_tenant(db, codes=("PAY", "CLM"))


@pytest.fixture(autouse=True)
def _no_login_rate_limit() -> Iterator[None]:
    """Most tests log in many times a minute; tests/test_production.py turns the limiter back on."""
    from app.ratelimit import limiter

    limiter.enabled = False
    yield
    limiter.enabled = False


@pytest.fixture(autouse=True)
def _fresh_cache() -> Iterator[None]:
    """Tables are truncated between tests, so cached results from another test must not leak."""
    cache_clear()
    yield
    cache_clear()


def login(client: TestClient) -> None:
    response = client.post("/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 200, response.text


@pytest.fixture
def anon_client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(anon_client: TestClient) -> TestClient:
    """Logged-in client (session cookie set)."""
    login(anon_client)
    return anon_client
