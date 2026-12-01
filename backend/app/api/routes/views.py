"""Saved views: a named, shareable set of dashboard filters (GET /views/{slug} for shared links)."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.common import Ctx, Envelope, get_tenant_ctx
from app.api.filters import RangeKey
from app.models import SavedView

router = APIRouter(prefix="/views", tags=["views"])
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
log = logging.getLogger(__name__)


class ViewFilters(BaseModel):
    """The dashboard filter query params a view restores, under the API's own names (see
    app.api.filters). Unknown keys are rejected; the tenant comes from the request, not the view."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    range: RangeKey | None = None
    from_: date | None = Field(None, alias="from")
    to: date | None = None
    compare: bool | None = None
    project_ids: list[int] | None = None
    job_ids: list[int] | None = None
    environments: list[str] | None = None
    browsers: list[str] | None = None
    os: list[str] | None = None

    def stored(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class ViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(None, max_length=200, pattern=SLUG_PATTERN, description="Generated from name if omitted")
    filters: ViewFilters = Field(default_factory=ViewFilters)
    created_by: str | None = None


class ViewUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    filters: ViewFilters | None = None


class ViewOut(BaseModel):
    id: int
    name: str
    slug: str
    filters: ViewFilters
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class Deleted(BaseModel):
    deleted: str


def _filters_out(v: SavedView) -> ViewFilters:
    try:
        return ViewFilters.model_validate(v.filters)
    except ValidationError:  # rows written before filters were validated
        known = {k: val for k, val in v.filters.items() if k in ViewFilters.model_fields or k == "from"}
        log.warning("saved view %s has unsupported filter keys %s", v.slug, sorted(set(v.filters) - set(known)))
        try:
            return ViewFilters.model_validate(known)
        except ValidationError:
            return ViewFilters()


def _out(v: SavedView) -> ViewOut:
    return ViewOut(
        id=v.id, name=v.name, slug=v.slug, filters=_filters_out(v), created_by=v.created_by,
        created_at=v.created_at, updated_at=v.updated_at,
    )  # fmt: skip


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:200] or "view"


def _get(ctx: Ctx, slug: str) -> SavedView:
    view = ctx.db.scalars(select(SavedView).where(SavedView.slug == slug, SavedView.tenant_id == ctx.tenant.id)).one_or_none()
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"View '{slug}' not found")
    return view


@router.get("", response_model=Envelope[list[ViewOut]])
def list_views(ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    views = ctx.db.scalars(select(SavedView).where(SavedView.tenant_id == ctx.tenant.id).order_by(SavedView.name))
    return ctx.wrap([_out(v) for v in views])


@router.post("", response_model=Envelope[ViewOut], status_code=status.HTTP_201_CREATED)
def create_view(body: ViewIn, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    view = SavedView(
        tenant_id=ctx.tenant.id, name=body.name, slug=body.slug or slugify(body.name),
        filters=body.filters.stored(), created_by=body.created_by,
    )  # fmt: skip
    ctx.db.add(view)
    try:
        ctx.db.commit()
    except IntegrityError as exc:
        ctx.db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Slug '{view.slug}' is already taken") from exc
    ctx.db.refresh(view)
    return ctx.wrap(_out(view))


@router.get("/{slug}", response_model=Envelope[ViewOut])
def get_view(slug: str, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    return ctx.wrap(_out(_get(ctx, slug)))


@router.put("/{slug}", response_model=Envelope[ViewOut])
def update_view(slug: str, body: ViewUpdate, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    view = _get(ctx, slug)
    if body.name is not None:
        view.name = body.name
    if body.filters is not None:
        view.filters = body.filters.stored()
    ctx.db.commit()
    ctx.db.refresh(view)
    return ctx.wrap(_out(view))


@router.delete("/{slug}", response_model=Envelope[Deleted])
def delete_view(slug: str, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    ctx.db.delete(_get(ctx, slug))
    ctx.db.commit()
    return ctx.wrap(Deleted(deleted=slug))
