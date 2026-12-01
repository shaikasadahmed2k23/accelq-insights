from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from tests.conftest import TEST_PASSWORD, TEST_USERNAME, login

PROTECTED = ["/api/snapshot", "/api/meta/filters", "/api/settings", "/sync/status", "/auth/me"]


@pytest.mark.parametrize("path", PROTECTED)
def test_protected_routes_return_401_without_cookie(anon_client: TestClient, path: str) -> None:
    assert anon_client.get(path).status_code == 401


def test_admin_sync_requires_session_or_admin_token(anon_client: TestClient) -> None:
    assert anon_client.post("/admin/sync").status_code == 401
    assert anon_client.post("/admin/sync", headers={"X-Admin-Token": "wrong"}).status_code == 403
    assert anon_client.post("/admin/sync", headers={"X-Admin-Token": "test-admin-token"}).status_code == 202
    login(anon_client)
    assert anon_client.post("/admin/sync").status_code == 202


def test_health_stays_public(anon_client: TestClient) -> None:
    assert anon_client.get("/health").json() == {"status": "ok", "db": "ok"}


def test_login_sets_httponly_lax_cookie_and_grants_access(anon_client: TestClient) -> None:
    response = anon_client.post("/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{auth.SESSION_COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=43200" in cookie
    assert "Secure" not in cookie  # APP_ENV=development
    me = anon_client.get("/auth/me")
    assert me.status_code == 200 and me.json()["username"] == TEST_USERNAME
    assert anon_client.get("/sync/status").status_code == 200
    assert anon_client.get("/api/settings", params={"tenant_id": 1}).status_code in (200, 404)  # auth passed


@pytest.mark.parametrize(
    ("username", "password"),
    [(TEST_USERNAME, "wrong password"), ("someone-else", TEST_PASSWORD), (TEST_USERNAME, "x" * 100)],
)
def test_wrong_credentials_return_401_and_no_cookie(anon_client: TestClient, username: str, password: str) -> None:
    response = anon_client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers
    assert anon_client.get("/auth/me").status_code == 401


def test_logout_clears_cookie(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 200
    response = client.post("/auth/logout")
    assert response.status_code == 200
    assert 'tei_session=""' in response.headers["set-cookie"] and "Max-Age=0" in response.headers["set-cookie"]
    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/snapshot").status_code == 401


def test_expired_and_tampered_tokens_are_rejected(anon_client: TestClient) -> None:
    settings = get_settings()
    expired, _ = auth.create_session_token(TEST_USERNAME, settings, now=datetime.now(UTC) - timedelta(hours=13))
    anon_client.cookies.set(auth.SESSION_COOKIE, expired)
    assert anon_client.get("/auth/me").status_code == 401

    valid, _ = auth.create_session_token(TEST_USERNAME, settings)
    anon_client.cookies.set(auth.SESSION_COOKIE, valid[:-2] + ("AA" if not valid.endswith("AA") else "BB"))
    assert anon_client.get("/auth/me").status_code == 401

    other = settings.model_copy(update={"jwt_secret": "another-secret-" + "y" * 40})
    forged, _ = auth.create_session_token(TEST_USERNAME, other)
    anon_client.cookies.set(auth.SESSION_COOKIE, forged)
    assert anon_client.get("/auth/me").status_code == 401


def test_cookie_is_secure_in_production(anon_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    production = get_settings().model_copy(update={"app_env": "production"})
    monkeypatch.setattr(auth, "get_settings", lambda: production)
    response = anon_client.post("/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 200 and "Secure" in response.headers["set-cookie"]


def test_cors_allows_credentials_for_configured_origin_only(anon_client: TestClient) -> None:
    preflight = {"Access-Control-Request-Method": "GET"}
    ok = anon_client.options("/api/snapshot", headers={"Origin": "http://localhost:5173", **preflight})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert ok.headers["access-control-allow-credentials"] == "true"
    other = anon_client.options("/api/snapshot", headers={"Origin": "https://evil.example", **preflight})
    assert "access-control-allow-origin" not in other.headers


def test_wildcard_origin_is_rejected() -> None:
    with pytest.raises(ValueError, match="explicit origins"):
        get_settings().model_validate({**get_settings().model_dump(), "frontend_origins": "*"})


def test_hash_password_round_trip() -> None:
    hashed = auth.hash_password("a long enough password", rounds=4)
    settings = get_settings().model_copy(update={"app_password_hash": hashed})
    assert auth.verify_credentials(TEST_USERNAME, "a long enough password", settings)
    assert not auth.verify_credentials(TEST_USERNAME, "nope", settings)
    with pytest.raises(ValueError):
        auth.hash_password("x" * 73)
