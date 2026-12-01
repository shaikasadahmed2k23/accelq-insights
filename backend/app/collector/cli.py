"""Collector CLI.

    python -m app.collector.cli sync [--tenant-id N]
    python -m app.collector.cli backfill --from 2026-01-01 --to 2026-11-30 [--tenant-id N]
    python -m app.collector.cli add-tenant --name "Acme" --base-url https://acme.accelq.com --timezone Asia/Kolkata
    python -m app.collector.cli add-project --tenant-id 2 --code PAY --name "Payments Portal"
    python -m app.collector.cli hash-password            # prompts; prints APP_PASSWORD_HASH=...

On Render this runs as a Cron Job (free web services sleep, so an in-process scheduler would
not fire). Exit code: 0 = every project synced, 1 = at least one project failed or nothing ran,
2 = invalid arguments / tenant.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
from collections.abc import Sequence
from datetime import date

from sqlalchemy import select

from app.auth import hash_password
from app.collector.runner import TenantNotSyncableError, run_backfill, run_sync
from app.collector.sync import ProjectSyncResult
from app.db import SessionLocal
from app.models import AppSettings, Project, SyncStatus, Tenant
from app.security import encrypt


def _print_results(results: Sequence[ProjectSyncResult]) -> int:
    if not results:
        print("Nothing synced (no eligible tenants/projects, or a sync was already running).")
        return 1
    print(f"{'tenant':>6}  {'project':<12}{'status':<9}{'records':>8}  error")
    for r in results:
        print(f"{r.tenant_id:>6}  {r.project_code:<12}{r.status.value:<9}{r.records_upserted:>8}  {r.error or ''}")
    return 0 if all(r.status == SyncStatus.SUCCESS for r in results) else 1


def _add_tenant(args: argparse.Namespace) -> int:
    api_key = args.api_key or os.environ.get("ACCELQ_API_KEY")
    if not api_key:
        print("Provide --api-key or set ACCELQ_API_KEY", file=sys.stderr)
        return 2
    with SessionLocal() as db, db.begin():
        tenant = Tenant(
            name=args.name,
            accelq_base_url=args.base_url,
            accelq_api_key_encrypted=encrypt(api_key),
            accelq_user_id=args.user_id,
            timezone=args.timezone,
            is_active=True,
            is_demo=False,
        )
        db.add(tenant)
        db.flush()
        db.add(AppSettings(tenant_id=tenant.id, build_version_param_key=args.build_version_key))
        print(f"Created tenant {tenant.id} ({tenant.name})")
    return 0


def _add_project(args: argparse.Namespace) -> int:
    with SessionLocal() as db, db.begin():
        if db.get(Tenant, args.tenant_id) is None:
            print(f"Tenant {args.tenant_id} does not exist", file=sys.stderr)
            return 2
        existing = db.scalar(
            select(Project).where(Project.tenant_id == args.tenant_id, Project.project_code == args.code)
        )
        if existing:
            existing.name = args.name
            print(f"Updated project {existing.id} ({args.code})")
        else:
            project = Project(tenant_id=args.tenant_id, project_code=args.code, name=args.name)
            db.add(project)
            db.flush()
            print(f"Created project {project.id} ({args.code})")
    return 0


def _hash_password(args: argparse.Namespace) -> int:
    if args.stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match", file=sys.stderr)
            return 2
    if len(password) < 12:
        print("Use at least 12 characters", file=sys.stderr)
        return 2
    try:
        hashed = hash_password(password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    # Single quotes keep docker compose / dotenv from expanding the $ signs in the hash.
    print(f"APP_PASSWORD_HASH='{hashed}'")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.collector.cli", description="ACCELQ collector")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", help="incremental sync (all active non-demo tenants by default)")
    p_sync.add_argument("--tenant-id", type=int)

    p_back = sub.add_parser("backfill", help="load history in 1-day chunks")
    p_back.add_argument("--from", dest="from_date", type=date.fromisoformat, required=True)
    p_back.add_argument("--to", dest="to_date", type=date.fromisoformat, required=True)
    p_back.add_argument("--tenant-id", type=int)

    p_tenant = sub.add_parser("add-tenant", help="register an ACCELQ tenant (API key stored encrypted)")
    p_tenant.add_argument("--name", required=True)
    p_tenant.add_argument("--base-url", required=True)
    p_tenant.add_argument("--api-key", help="defaults to $ACCELQ_API_KEY (keeps it out of shell history)")
    p_tenant.add_argument("--user-id")
    p_tenant.add_argument("--timezone", default="UTC", help="ACCELQ server timezone, e.g. Asia/Kolkata")
    p_tenant.add_argument("--build-version-key", help="runConfig parameter holding the build version")

    p_project = sub.add_parser("add-project", help="register (or rename) a project to sync")
    p_project.add_argument("--tenant-id", type=int, required=True)
    p_project.add_argument("--code", required=True)
    p_project.add_argument("--name", required=True)

    p_hash = sub.add_parser("hash-password", help="bcrypt hash for APP_PASSWORD_HASH")
    p_hash.add_argument("--stdin", action="store_true", help="read the password from stdin instead of prompting")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        if args.command == "sync":
            return _print_results(run_sync(args.tenant_id))
        if args.command == "backfill":
            if args.to_date < args.from_date:
                parser.error("--to must be on or after --from")
            return _print_results(run_backfill(args.from_date, args.to_date, args.tenant_id))
        if args.command == "add-tenant":
            return _add_tenant(args)
        if args.command == "hash-password":
            return _hash_password(args)
        return _add_project(args)
    except TenantNotSyncableError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
