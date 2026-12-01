from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DRIVER_PREFIX = "postgresql+psycopg://"


def normalize_database_url(url: str) -> str:
    """Force the psycopg (v3) driver.

    Render (and Heroku-style providers) hand out ``postgres://...``; SQLAlchemy needs
    ``postgresql+psycopg://...`` to select psycopg v3.
    """
    url = url.strip()
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
        if url.startswith(prefix):
            return _DRIVER_PREFIX + url[len(prefix):]
    return url


class Settings(BaseSettings):
    # hide_input_in_errors: a validation error must never echo secrets into the logs.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)

    database_url: str
    encryption_key: str
    app_env: Literal["development", "staging", "production"] = "development"

    # Collector
    accelq_client: Literal["mock", "http"] = "mock"
    accelq_requests_per_second: float = 2.0
    accelq_timeout_seconds: float = 30.0
    enable_scheduler: bool = False
    # POST /admin/sync is disabled (503) while this is unset.
    admin_token: str | None = None

    # Dashboard API
    default_tenant_id: int | None = None  # used when a request has no ?tenant_id=
    frontend_origins: str = ""  # comma-separated CORS origins (explicit; "*" is rejected)

    # Auth (single shared login for v1). Login is disabled (503) until all three are set.
    app_username: str | None = None
    app_password_hash: str | None = None  # bcrypt; generate with `python -m app.collector.cli hash-password`
    jwt_secret: str | None = None
    session_hours: int = 12
    # Proxies in front of the app that append to X-Forwarded-For (Render: 1). The login rate limit
    # keys on the entry the outermost trusted proxy added, which a client cannot forge.
    forwarded_hops: int = 1

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origins(self) -> list[str]:
        """Dev only: in production the SPA is served by this app (same origin), so no CORS at all."""
        if self.is_production:
            return []
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _production_ready(self) -> "Settings":
        """Refuse to boot in production with missing or example secrets."""
        if self.is_production:
            problems = production_problems(self)
            if problems:
                raise ValueError("Refusing to start with APP_ENV=production: " + "; ".join(problems))
        return self

    @field_validator("frontend_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: str) -> str:
        if any(o.strip() == "*" for o in value.split(",")):
            raise ValueError("FRONTEND_ORIGINS must list explicit origins; '*' is not allowed with credentials")
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _strong_jwt_secret(cls, value: str | None) -> str | None:
        if value is not None and len(value) < 32:
            raise ValueError(
                "JWT_SECRET must be at least 32 characters "
                '(python -c "import secrets; print(secrets.token_urlsafe(48))")'
            )
        return value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("encryption_key")
    @classmethod
    def _validate_encryption_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "ENCRYPTION_KEY must be a urlsafe base64-encoded 32-byte Fernet key. Generate one with: "
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            ) from exc
        return value


# Values from .env.example and the docs: never acceptable in production.
EXAMPLE_VALUES = {
    "database_url": {"postgresql+psycopg://insights:insights@localhost:5432/insights"},
    "jwt_secret": {"change-me", "changeme", "example", "secret"},
    "app_password_hash": {"change-me", "changeme", "example"},
    "encryption_key": {"change-me", "changeme", "example"},
}


def production_problems(settings: "Settings") -> list[str]:
    """Why these settings must not run in production (empty list = fine)."""
    problems = []
    for field in ("database_url", "jwt_secret", "encryption_key", "app_password_hash"):
        value = (getattr(settings, field) or "").strip()
        if not value:
            problems.append(f"{field.upper()} is missing")
        elif value in EXAMPLE_VALUES[field]:
            problems.append(f"{field.upper()} is the example value")
    if settings.app_password_hash and not settings.app_password_hash.startswith("$2"):
        problems.append("APP_PASSWORD_HASH is not a bcrypt hash (python -m app.collector.cli hash-password)")
    if not settings.app_username:
        problems.append("APP_USERNAME is missing")
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
