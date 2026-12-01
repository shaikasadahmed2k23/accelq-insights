"""Production hardening: login rate limit, security headers, SPA serving, production config."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import Settings, production_problems
from app.middleware import CONTENT_SECURITY_POLICY, SecurityHeadersMiddleware
from app.models import RateLimitCounter
from app.ratelimit import limiter
from app.web import mount_spa
from tests.conftest import TEST_PASSWORD, TEST_USERNAME


@pytest.fixture
def limited(db: Session) -> Iterator[None]:
    db.execute(delete(RateLimitCounter))
    db.commit()
    limiter.enabled = True
    yield
    limiter.enabled = False


def _attempt(client: TestClient, password: str = "wrong") -> int:
    return client.post("/auth/login", json={"username": TEST_USERNAME, "password": password}).status_code


def test_login_is_limited_to_5_per_minute_with_retry_after(anon_client: TestClient, limited: None) -> None:
    assert [_attempt(anon_client) for _ in range(5)] == [401] * 5
    blocked = anon_client.post("/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert blocked.status_code == 429  # even the right password, until the window resets
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60
    assert "Too many login attempts" in blocked.json()["detail"]


def test_counters_are_shared_in_postgres(anon_client: TestClient, limited: None, db: Session) -> None:
    """The count lives in the database, so every gunicorn worker sees the same number."""
    for _ in range(3):
        _attempt(anon_client)
    counts = sorted(r.count for r in db.query(RateLimitCounter).all())
    assert counts == [3, 3]  # the per-minute and the per-hour window


def test_hourly_limit_of_20(anon_client: TestClient, limited: None, db: Session) -> None:
    """Spread over several minute windows the hourly limit still applies: simulate 4 full minutes."""
    for _ in range(4):
        assert [_attempt(anon_client) for _ in range(5)] == [401] * 5
        # Expire only the per-minute window (its key names the "1 minute" limit).
        for row in db.query(RateLimitCounter).all():
            if "minute" in row.key:
                db.delete(row)
        db.commit()
    assert _attempt(anon_client) == 429  # 21st attempt within the hour


def test_successful_login_under_the_limit(anon_client: TestClient, limited: None) -> None:
    assert _attempt(anon_client, TEST_PASSWORD) == 200


def test_security_headers_on_api_and_errors(anon_client: TestClient) -> None:
    for path in ("/health", "/api/snapshot", "/api/does-not-exist"):
        r = anon_client.get(path)
        assert r.headers["Content-Security-Policy"] == CONTENT_SECURITY_POLICY, path
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert r.headers["X-Frame-Options"] == "DENY"
        assert "Strict-Transport-Security" not in r.headers  # development
    assert "'unsafe-inline'" not in CONTENT_SECURITY_POLICY and "frame-ancestors 'none'" in CONTENT_SECURITY_POLICY


def test_hsts_only_when_enabled() -> None:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware, hsts=True)

    @app.get("/x")
    def x() -> dict[str, str]:
        return {}

    assert "max-age=31536000" in TestClient(app).get("/x").headers["Strict-Transport-Security"]


@pytest.fixture
def spa(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # as in production

    @app.get("/api/known")
    def known() -> dict[str, str]:
        return {"ok": "yes"}

    mount_spa(app, tmp_path)
    return TestClient(app)


def test_spa_routes_and_cache_headers(spa: TestClient) -> None:
    for path in ("/", "/flakiness?range=90d", "/executions/runs/42", "/assets", "/assets?assets_mode=monthly", "/users/3"):
        r = spa.get(path)
        assert r.status_code == 200 and r.text.startswith("<!doctype html>"), path
        assert r.headers["Cache-Control"] == "no-cache", path
    asset = spa.get("/assets/index-abc123.js")
    assert asset.status_code == 200 and asset.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert spa.get("/assets/missing.js").status_code == 404
    assert spa.get("/favicon.svg").headers["Cache-Control"] == "public, max-age=3600"
    assert spa.get("/api/known").json() == {"ok": "yes"}


@pytest.mark.parametrize(
    "path", ["/api/nope", "/api", "/auth/nope", "/sync/x", "/admin/x", "/health/x", "/docs", "/openapi.json", "/redoc"]
)
def test_backend_paths_never_fall_back_to_html(spa: TestClient, path: str) -> None:
    r = spa.get(path)
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json"), path
    assert r.json() == {"detail": "Not Found"}


def test_unknown_api_path_is_json_404_in_the_real_app(anon_client: TestClient) -> None:
    r = anon_client.get("/api/definitely/not/here")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


GOOD: dict[str, object] = {
    "database_url": "postgresql+psycopg://u:p@db.internal:5432/prod",
    "encryption_key": "zWb3p3QYgdQ4sFQ4x3E9zjM1PwV2t7JwD5sB0v3bH0Y=",
    "jwt_secret": "j" * 48,
    "app_username": "admin",
    "app_password_hash": "$2b$12$" + "a" * 53,
}


def test_production_boot_check() -> None:
    assert production_problems(Settings(**GOOD)) == []  # type: ignore[arg-type]
    ok = Settings(**GOOD, app_env="production")  # type: ignore[arg-type]
    assert ok.is_production and ok.cors_origins == [] and ok.secure_cookies


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"jwt_secret": None}, "JWT_SECRET is missing"),
        ({"app_password_hash": None}, "APP_PASSWORD_HASH is missing"),
        ({"app_password_hash": "change-me"}, "APP_PASSWORD_HASH is the example value"),
        ({"database_url": "postgresql+psycopg://insights:insights@localhost:5432/insights"}, "DATABASE_URL is the example value"),
        ({"database_url": " "}, "DATABASE_URL is missing"),
    ],
)
def test_production_refuses_missing_or_example_values(override: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Settings(**{**GOOD, **override}, app_env="production")  # type: ignore[arg-type]
    Settings(**{**GOOD, **override}, app_env="development")  # type: ignore[arg-type]  # development still boots


def test_seed_refuses_production_without_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import seed

    monkeypatch.setattr(seed, "get_settings", lambda: Settings(**GOOD, app_env="production"))  # type: ignore[arg-type]
    monkeypatch.delenv("SEED_DEMO", raising=False)
    with pytest.raises(SystemExit, match="SEED_DEMO=true"):
        seed.require_seed_allowed()
    monkeypatch.setenv("SEED_DEMO", "true")
    seed.require_seed_allowed()


def test_spoofed_forwarded_for_does_not_reset_the_limit(anon_client: TestClient, limited: None) -> None:
    """A client can put anything at the left of X-Forwarded-For; the proxy appends the real IP on the
    right (FORWARDED_HOPS=1). Changing the spoofed part on every attempt must not help."""
    codes = [
        anon_client.post(
            "/auth/login",
            json={"username": TEST_USERNAME, "password": "wrong"},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"},
        ).status_code
        for i in range(6)
    ]
    assert codes == [401] * 5 + [429]
    # A different real client (different right-most entry) has its own budget.
    other = anon_client.post(
        "/auth/login", json={"username": TEST_USERNAME, "password": "wrong"}, headers={"X-Forwarded-For": "198.51.100.9"}
    )
    assert other.status_code == 401
