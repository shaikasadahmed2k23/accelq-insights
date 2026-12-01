from fastapi import APIRouter, Depends

from app.auth import require_user

from app.api.routes import assets, executions, flakiness, meta, regression, runs, settings, snapshot, users, views

# Every dashboard route requires a session.
api_router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
for module in (meta, snapshot, executions, runs, flakiness, regression, users, assets, views, settings):
    api_router.include_router(module.router)
