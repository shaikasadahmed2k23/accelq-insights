import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import auth
from app.api.routes import api_router
from app.collector.scheduler import start_scheduler
from app.config import get_settings
from app.db import get_db
from app.logging_config import configure_logging
from app.middleware import AccessLogMiddleware, SecurityHeadersMiddleware
from app.ratelimit import limiter, rate_limit_exceeded_handler
from app.routers import sync
from app.web import mount_spa, static_dir

# Validates the environment first: in production, missing or example secrets stop the boot here.
settings = get_settings()
configure_logging(json_logs=settings.is_production)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.scheduler = start_scheduler() if settings.enable_scheduler else None
    logger.info("startup", extra={"app_env": settings.app_env, "spa": bool(static_dir())})
    try:
        yield
    finally:
        if app.state.scheduler is not None:
            app.state.scheduler.shutdown(wait=False)


# The interactive docs and the schema are for development; production serves neither (they 404).
docs = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Test Execution Insights API", version="1.0.0", lifespan=lifespan, **docs)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

if settings.cors_origins:  # development only (Vite on another port); empty in production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # explicit list; config rejects "*"
        allow_credentials=True,  # the session cookie
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )
app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
app.add_middleware(AccessLogMiddleware)

app.include_router(auth.router)
app.include_router(sync.router)
app.include_router(api_router)


@app.get("/health")
def health(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Health check: database unreachable")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "error", "db": "unreachable"}
    return {"status": "ok", "db": "ok"}


# The built frontend, when present (the production image). Registered last: its catch-all route
# must not shadow any API route.
_spa = static_dir()
if _spa is not None:
    mount_spa(app, _spa)
