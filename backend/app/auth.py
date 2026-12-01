"""Single shared login (v1).

Credentials come from APP_USERNAME + APP_PASSWORD_HASH (bcrypt). POST /auth/login sets an
httpOnly, SameSite=Lax session cookie (Secure when APP_ENV=production) holding an HS256 JWT signed
with JWT_SECRET that expires after SESSION_HOURS (12h). Every /api route, /admin/sync and
/sync/status require it; /health stays public.
"""


import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.ratelimit import LOGIN_LIMIT, limiter

SESSION_COOKIE = "tei_session"
JWT_ALGORITHM = "HS256"
BCRYPT_MAX_BYTES = 72

# Declared as a security scheme so the OpenAPI contract documents the cookie.
cookie_scheme = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)
router = APIRouter(prefix="/auth", tags=["auth"])

_UNAUTHORIZED = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")


def hash_password(password: str, rounds: int = 12) -> str:
    raw = password.encode()
    if len(raw) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes (bcrypt limit)")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=rounds)).decode()


def _configured(settings: Settings) -> bool:
    return bool(settings.app_username and settings.app_password_hash and settings.jwt_secret)


def verify_credentials(username: str, password: str, settings: Settings) -> bool:
    """Constant-time-ish: the bcrypt check always runs, even when the username is wrong."""
    expected_user = settings.app_username or ""
    stored_hash = (settings.app_password_hash or "").encode()
    raw = password.encode()
    try:
        password_ok = len(raw) <= BCRYPT_MAX_BYTES and bcrypt.checkpw(raw, stored_hash)
    except ValueError:  # malformed stored hash
        password_ok = False
    return secrets.compare_digest(username.encode(), expected_user.encode()) and password_ok


def create_session_token(username: str, settings: Settings, now: datetime | None = None) -> tuple[str, datetime]:
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(hours=settings.session_hours)
    token = jwt.encode(
        {"sub": username, "iat": issued, "exp": expires}, settings.jwt_secret or "", algorithm=JWT_ALGORITHM
    )
    return token, expires


class SessionUser(BaseModel):
    username: str
    expires_at: datetime


def require_user(token: str | None = Depends(cookie_scheme)) -> SessionUser:
    settings = get_settings()
    if not token or not _configured(settings):
        raise _UNAUTHORIZED
    try:
        claims = jwt.decode(
            token, settings.jwt_secret or "", algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError as exc:
        raise _UNAUTHORIZED from exc
    if claims["sub"] != settings.app_username:  # username changed since the token was issued
        raise _UNAUTHORIZED
    return SessionUser(username=claims["sub"], expires_at=datetime.fromtimestamp(claims["exp"], tz=UTC))


def optional_user(token: str | None = Depends(cookie_scheme)) -> SessionUser | None:
    try:
        return require_user(token)
    except HTTPException:
        return None


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=200)


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


@router.post("/login", response_model=SessionUser, responses={429: {"description": "Too many login attempts (Retry-After)"}})
@limiter.limit(LOGIN_LIMIT)
def login(request: Request, body: LoginIn, response: Response) -> SessionUser:
    """5 attempts per minute and 20 per hour per client IP (app.ratelimit)."""
    settings = get_settings()
    if not _configured(settings):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Login disabled: set APP_USERNAME, APP_PASSWORD_HASH and JWT_SECRET"
        )
    if not verify_credentials(body.username, body.password, settings):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    token, expires = create_session_token(body.username, settings)
    _set_cookie(response, token, settings)
    return SessionUser(username=body.username, expires_at=expires)


class LoggedOut(BaseModel):
    logged_out: bool = True


@router.post("/logout", response_model=LoggedOut)
def logout(response: Response) -> LoggedOut:
    """Clears the cookie. (Stateless JWT: a copied token stays valid until it expires; rotate
    JWT_SECRET to revoke every session.)"""
    settings = get_settings()
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=settings.secure_cookies, samesite="lax")
    return LoggedOut()


@router.get("/me", response_model=SessionUser)
def me(user: SessionUser = Depends(require_user)) -> SessionUser:
    return user
