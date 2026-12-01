# Test Execution Insights: Backend

A read-only analytics backend. It collects data from ACCELQ's public External APIs into Postgres and serves dashboards.

- **Phase 1** set up the project: the 12-table schema, migrations, local Docker and demo seed data.
- **Phase 2** added the **collector**: an ACCELQ API client, a field mapper, an incremental/backfill sync engine, and three ways to trigger a sync (CLI, scheduler, admin API).
- **Phase 3** adds the **dashboard read API** (`/api/*`). It reads only from Postgres, and all aggregation happens in SQL.

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2.0 (typed, sync) · Alembic · Pydantic v2 · PostgreSQL 16 (psycopg 3) · httpx + tenacity · APScheduler · Fernet encryption

```
backend/
  app/
    main.py              FastAPI app, /health, lifespan (optional scheduler)
    config.py            Settings from env; normalizes postgres:// -> postgresql+psycopg://
    db.py                engine, SessionLocal, Base (+ naming conventions), get_db
    security.py          Fernet encrypt/decrypt for ACCELQ API keys
    upsert.py            batched INSERT ... ON CONFLICT DO UPDATE helper
    models/              core.py, execution.py, activity.py, system.py (12 tables)
    collector/
      client.py          AccelqClient protocol, HttpAccelqClient, MockAccelqClient
      mapper.py          raw record -> RunUpsert (FIELD_MAP)
      sync.py            incremental sync, backfill, advisory lock, sync_runs bookkeeping
      runner.py          session-owning entry points shared by CLI / scheduler / API
      cli.py             python -m app.collector.cli ...
      scheduler.py       APScheduler job (ENABLE_SCHEDULER=true)
    routers/sync.py      POST /admin/sync, GET /sync/status
  alembic/               migrations
  scripts/seed.py        idempotent demo data (demo tenant only)
  tests/                 pytest, runs against a real Postgres test database
docker-compose.yml       db (postgres:16) + api (:8000)
```

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | (required) | Postgres URL. `postgres://`, `postgresql://` and `postgresql+psycopg://` all work, because the app normalizes them to the psycopg 3 driver. |
| `ENCRYPTION_KEY` | (required) | Fernet key that encrypts tenant ACCELQ API keys. The app refuses to start if the key is invalid. **If you lose or rotate this key, stored API keys can no longer be decrypted.** |
| `APP_ENV` | `development` | `development`, `staging` or `production`. `production` turns on the boot check, Secure cookies, HSTS and JSON logs, and turns off `/docs` and CORS (see [Production image](#production-image)). |
| `ACCELQ_CLIENT` | `mock` | `mock` serves deterministic fake data. `http` calls the real ACCELQ API. |
| `ACCELQ_REQUESTS_PER_SECOND` | `2` | Client-side rate limit for the HTTP client. |
| `ACCELQ_TIMEOUT_SECONDS` | `30` | HTTP timeout per request. |
| `ENABLE_SCHEDULER` | `false` | Runs the in-process APScheduler sync job. Enable it only on an always-on host. |
| `ADMIN_TOKEN` | (unset) | Shared secret for `POST /admin/sync`. While it is unset, the endpoint returns 503. |
| `DEFAULT_TENANT_ID` | (unset) | Tenant used by `/api/*` when a request has no `?tenant_id=`. Locally this is the demo tenant (1). |
| `FRONTEND_ORIGINS` | (empty) | Development only: comma-separated CORS origins (the Vite dev server). `*` is rejected, because credentials are allowed. Ignored in production, where the SPA is same-origin. |
| `APP_USERNAME` | (unset) | The single shared login (v1). |
| `APP_PASSWORD_HASH` | (unset) | bcrypt hash, generated with `python -m app.collector.cli hash-password`. In `.env`, keep it in single quotes. |
| `JWT_SECRET` | (unset) | Signs session tokens; at least 32 characters. Rotating it signs out every user. Login returns 503 until all three auth variables are set. |
| `SESSION_HOURS` | `12` | How long a session lasts. |
| `TEST_DATABASE_URL` | (set by compose) | Database used by pytest. Its name must end in `_test`. |
| `PORT` | `8000` | The port the server listens on in the container. Render sets it automatically. |
| `WEB_CONCURRENCY` | `2` | gunicorn workers in the production image. |
| `FORWARDED_ALLOW_IPS` | `*` | Proxies whose `X-Forwarded-*` headers are trusted (production image). |
| `FORWARDED_HOPS` | `1` | Proxies that append to `X-Forwarded-For` (Render: 1). The login rate limit keys on the entry the outermost of them added, never on the client-controlled left end. |
| `STATIC_DIR` | `/app/static` in the image | The built SPA to serve. Without it (development) only the API is served. |
| `SEED_DEMO` | (unset) | Must be `true` for `python -m scripts.seed` to run with `APP_ENV=production`. |

Generate the secrets:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_urlsafe(24))"                                # ADMIN_TOKEN
```

## Local setup (Docker)

```bash
cp .env.example .env          # then fill in ENCRYPTION_KEY (and ADMIN_TOKEN)
docker compose up -d --build  # starts Postgres; the api container runs `alembic upgrade head`, then uvicorn
curl localhost:8000/health    # {"status":"ok","db":"ok"}
```

Compose mounts `./backend` into the container and installs the dev dependencies (pytest).
If port 5432 is already in use, set `POSTGRES_HOST_PORT=5433` in `.env`.
On Git Bash for Windows, put `MSYS_NO_PATHCONV=1` in front of the `docker compose exec … alembic` commands.

### Migrations

```bash
docker compose exec api alembic upgrade head
docker compose exec api alembic revision --autogenerate -m "describe"   # then review the generated file
docker compose exec api alembic check                                   # fails if the models and the DB differ
```

Enums are stored as `VARCHAR(32)` plus a named `CHECK` constraint (for example `ck_runs_run_status`), not as native Postgres enums.
To add a value, change the Python `StrEnum`, then write a migration that drops the constraint and creates it again with the new list.

### Tests

```bash
docker compose exec api pytest
```

The tests run against `insights_test` on the compose Postgres. Pytest creates that database if it is missing, rebuilds the schema through the real migrations, and truncates all tables before each test.

They cover:

- idempotent re-sync
- pagination (250 records → 3 pages)
- retry on 429/5xx/timeouts, honouring Retry-After, and giving up after 5 attempts with a `failed` row in `sync_runs`
- the 2-hour cursor overlap, including runs that finish after an earlier sync
- per-project failure isolation
- the advisory lock
- the mapper's handling of missing or garbage fields
- the server-timezone date format sent to ACCELQ
- the rate limiter
- the seed refusing to clean up a non-demo tenant

## Demo seed data

```bash
docker compose exec api python -m scripts.seed   # prints the default flaky-test count and fails outside 8-15
```

The seed creates a **demo tenant** (`is_demo=true`) containing:

- 4 projects
- 12 jobs; only two of them have `is_regression=true`
- 200 test cases
- 2,000 runs over the last 90 days, with about 40k test results
- 15 users and about 2.7k activity events
- 1,200 assets
- 2 saved views (`regression-health`, `staging-chrome-7d`), stored under API filter names only
- app_settings

The seed prints outcome stats, which currently show:

- about 22% failed runs
- 94.6% final-attempt test pass rate (93.6% on the first attempt)
- about 31% of failed results retried, and about 68% of those retries passing

The data also contains these patterns:

- flaky tests that fail 10–20% of the time
- environment-outage runs, where most tests fail
- one regression that was introduced 30 days ago and fixed 20 days ago (Payments and Claims projects)
- aborted runs, with their remaining tests recorded as `not_run`

Guarantees:

- **Idempotent and deterministic.** Writes are upserts on natural keys, and the seed uses `random.Random(42)`. Running it again creates no duplicates.
- **Counts follow the final attempt.** For every run, `pass + fail + not_run + skipped = total_test_count = the number of distinct test cases`, and each count matches the status of each test case's final attempt. The seed checks this before it commits.
- **Demo tenants only.** The only deletes in the seed live in `prune_stale_demo_rows()`. It removes seed rows that the current run did not rewrite, because timestamps move with "today". It raises `NotDemoTenantError` for any tenant that is not a demo tenant. The seed also refuses to write into an existing tenant with the same name that is not flagged as demo.

## Collector

### How a sync works

- **Per project.** Each project sync writes one `sync_runs` row. It starts as `running` and ends as `success` or `failed`, with `records_upserted`, `error_message` and `cursor_value`. A failure in one project is recorded, and the remaining projects still sync.
- **Incremental window.** The window runs from `(last successful cursor − 2h)` to `now`. The 2-hour overlap re-reads runs that were still executing at the previous sync, so their final status gets stored. The first sync for a project looks back 7 days.
- **Paging.** Pages hold up to 100 records. The sync keeps fetching until a page comes back short or empty, and commits after each page.
- **Upserts.** Projects, jobs and runs are written with `INSERT … ON CONFLICT DO UPDATE`.
  - The full API record is kept in `runs.raw`.
  - Browser and OS names are normalised to one display form by `CANONICAL` in `app/collector/mapper.py` (`chrome` → `Chrome`, `msedge` → `Edge`, `win` → `Windows 10`, `ubuntu 22.04` → `Ubuntu 22.04`). Unknown values are kept as sent; `runs.raw` keeps the source spelling. Migration `7c1e2a9b4d10` applied the same mapping to existing rows and saved views.
  - The collector never writes `jobs.is_regression` or `jobs.test_type`, because the client sets those.
  - `build_version` is read from `run_config[app_settings.build_version_param_key]` when that key is configured.
- **Backfill.** Backfill walks the date range in 1-day UTC chunks to stay under the 100-record page cap. Backfill rows store no cursor, so they never move the incremental cursor.
- **Locking.** A Postgres advisory lock per tenant (`pg_try_advisory_lock(7301, tenant_id)`) means two syncs for the same tenant never overlap. The second one is skipped with a warning.
- **Which tenants sync.** Only active, non-demo tenants are synced.

### Pointing it at ACCELQ

The HTTP client's endpoint path, auth header names and filter parameter names all live in one block at the top of [client.py](backend/app/collector/client.py), marked **TO CONFIRM WITH ACCELQ DOCS**. Confirm them against the official docs before using `ACCELQ_CLIENT=http`.

How the HTTP client behaves:

- Dates are sent as `dd-mm-yyyy` and times as `HH:MM`, converted from UTC into the tenant's ACCELQ server timezone (`tenants.timezone`). The window is rounded outward to whole minutes.
- 429, 5xx and timeout/transport errors are retried up to 5 attempts in total, with exponential backoff and jitter. A `Retry-After` header is honoured, capped at 120 s.
- Other 4xx errors fail immediately.
- Requests are rate-limited to `ACCELQ_REQUESTS_PER_SECOND`.

All response field names live in `FIELD_MAP` in [mapper.py](backend/app/collector/mapper.py), and status names in `STATUS_MAP` in the same file. When you see real responses, edit only those two dicts.

- A missing or malformed field becomes `None`; it never crashes the sync.
- NOT NULL text columns fall back to `"unknown"`.
- Jobs are currently keyed by `testSuiteName`. Runs without a suite get `job_id` NULL.

`fetch_test_results`, `fetch_users` and `fetch_assets` raise `NotImplementedError("endpoint not confirmed")` in the HTTP client. The mock returns empty lists for them.

### CLI

```bash
# Register a tenant. The API key is read from $ACCELQ_API_KEY so it stays out of shell history, and is stored encrypted.
ACCELQ_API_KEY=... python -m app.collector.cli add-tenant --name "Acme" \
    --base-url https://acme.accelq.com --user-id svc@acme --timezone Asia/Kolkata --build-version-key buildVersion
python -m app.collector.cli add-project --tenant-id 2 --code PAY --name "Payments Portal"

python -m app.collector.cli sync                     # all active non-demo tenants
python -m app.collector.cli sync --tenant-id 2
python -m app.collector.cli backfill --from 2026-01-01 --to 2026-11-30 [--tenant-id 2]
```

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Every project synced. |
| `1` | A project failed, or nothing ran. |
| `2` | Bad arguments, or the tenant is unknown, a demo tenant, or inactive. |

### API

- **`POST /admin/sync[?tenant_id=N]`** with header `X-Admin-Token: $ADMIN_TOKEN` starts a sync as a background task.
  - Returns `202` when the sync is accepted.
  - Returns `403` for a wrong token, `400` for a demo, unknown or inactive tenant, and `503` when `ADMIN_TOKEN` is unset.
- **`GET /sync/status`** returns one entry per tenant. It drives "Last synced 12 min ago" in the UI.
  - Each entry has `last_synced_at`, `last_status`, `records_upserted`, `next_sync_at` and `last_error`, plus each project's latest `sync_runs` row.
  - `next_sync_at` comes from the scheduler when it is running. Otherwise it is `last_synced_at + app_settings.sync_interval_minutes`.

### Scheduler

`ENABLE_SCHEDULER=true` starts an APScheduler job in the FastAPI lifespan. It syncs all tenants every `min(app_settings.sync_interval_minutes)` minutes, and it never runs two of its own syncs at once.
Use the scheduler only on an always-on instance. On Render, use the cron job in `render.yaml`, or the GitHub Actions fallback (see [Deploy to Render](#deploy-to-render)).

## Dashboard API (read-only, `/api/*`)

Every route needs a login session (see **Authentication** below). Dashboards read only from Postgres, never from ACCELQ. All aggregation runs in SQL using `date_trunc`, `percentile_cont`, window functions, `FILTER` and `ROLLUP`. Python only reshapes aggregated rows.

### Common filters

Every endpoint accepts the same query parameters, so a dashboard URL can be shared:

```
?range=7d|30d|90d|quarter|custom  [&from=YYYY-MM-DD&to=YYYY-MM-DD]   default 30d
&compare=true                     also return the previous period of equal length
&project_ids=1&project_ids=2  &job_ids=..  &environments=..  &browsers=..  &os=..   (repeatable)
&tenant_id=N                      defaults to DEFAULT_TENANT_ID
```

- **Periods** are whole UTC days, half-open `[start, end)`.
  - `7d`, `30d` and `90d` cover the last N days, including today.
  - `quarter` covers the current calendar quarter up to today.
  - `custom` covers `from` through `to`, both inclusive.
- **Previous period:** it has the same length and ends where the current period starts.
- **One filter helper:** filtering is implemented once, in `apply_run_filters()` ([filters.py](backend/app/api/filters.py)).

Every response has this shape:

```json
{"data": ..., "meta": {"last_synced_at": "...", "filters_applied": {...}, "data_source": "collected|demo|unconfirmed", "section_sources": {}}}
```

- **`meta.cached`** is `true` when the response came from the in-process cache (see **Caching** below).
- **`filters_applied.ignored`** lists the filters an endpoint does not use. For example, `/snapshot` ignores the date range.
- **`data_source`** says where the numbers come from:
  - `demo` for demo (seed) tenants.
  - `unconfirmed` for users, activity and asset endpoints on real tenants, until the ACCELQ endpoints for them are confirmed.
  - `collected` for everything else.

### Endpoints

| Area | Endpoints |
|---|---|
| Meta | `GET /api/meta/filters` |
| Snapshot | `GET /api/snapshot`: all-time data; only the project filter applies. Fields are prefixed `last_run_*` or `all_time_*`. `totals` is the per-project table's Total row, summed in SQL over the same rows; `totals.all_time_pass_rate` is pooled (all passes / all tests executed), not an average of project rates. |
| Executions | `GET /api/executions/summary` (with `compare=true`: `previous` and `delta`, including `failed_runs`), `/timeseries?granularity=day\|week`, `/breakdown?by=project\|job\|environment\|browser\|os\|trigger`, `/top-failing-tests?limit=` (includes `project_name`), `/failure-categories`, `/queue` |
| Runs | `GET /api/runs?page=&page_size=&sort=-started_at&status=&test_case_id=&test_status=` and `GET /api/runs/{id}` (includes retries). `test_case_id` + `test_status=fail` lists the runs where that test's final attempt failed, so the count matches `failures` in top-failing-tests. Sort keys: `started_at`, `project`, `job`, `scenario`, `environment`, `platform`, `duration_seconds`, `queue_seconds`, `pass_count`, `fail_count`, `not_run_count`, `pass_rate`, `total_test_count`, `status` (prefix `-` for descending). |
| Flakiness | `GET /api/flakiness/summary` (overall + `per_project`), `/tests?limit=&only_flaky=` (each test has a `timeline` of `{run_id, started_at, status, is_outage, build_version}`, oldest first; outage and not-run entries are shown but not counted), `/by-dimension?by=environment\|browser\|hour_of_day&tz=` (`tz` = IANA zone for hours; aliases Postgres doesn't know fall back to the zone's current offset). Optional overrides: `min_runs`, `threshold_pct`, `last_n`, `outage_threshold_pct`. |
| Regression | `GET /api/regression/summary?pass_only=`, `/trend`, `/slowest-tests?pass_only=`, `/parallelism`. Only nominated jobs are used; `job_ids` picks among them. `summary.nominated_jobs` lists every nominated job, `jobs` the ones left after filters; with `compare=true`, `previous` holds the previous period's numbers. |
| Users | `GET /api/users/summary?dormant_days=` (DAU/WAU/MAU as of the last complete day, total users, licence utilisation = MAU / users, dormant count), `/active`, `/heatmap?activity_type=` (with `total_events`), `/leaderboard` (adds `tests_created`, `tests_edited`, `jobs_triggered`), `/dormant?days=&never_active_only=`, `/users/{id}` (triggered runs carry `job_id`), `/users/{id}/activity?granularity=day\|week` |
| Assets | `GET /api/assets/summary`, `/timeseries?mode=cumulative\|monthly&granularity=week\|month`, `/by-creator`, `/velocity?sprint_days=14` (adds `creators`, `per_person`, `avg_per_person_per_sprint`), `/reuse-ratio`, `/stale?days=&page=&limit=&sort=` (paginated; sort by `last_executed`, `name`, `type`, `project`, `created_by`, each also `-key`), `/maintenance` (`self_healing_available`) |
| Views | `GET/POST /api/views`, `GET/PUT/DELETE /api/views/{slug}`. `filters` is a typed `ViewFilters` object with the dashboard filter param names only (`range`, `from`, `to`, `compare`, `project_ids`, `job_ids`, `environments`, `browsers`, `os`); unknown keys are rejected with 422. |
| Settings | `GET/PUT /api/settings` and `PUT /api/jobs/{id}/regression {"is_regression": bool}` |

### Definitions

The full definitions live in the module docstrings.

- **pass_rate** = pass / tests_executed. Not-run and skipped results count in the denominator.
- **Final attempt:** test-level numbers use each test's final attempt in a run, so they reconcile with the run counts.
- **Timeseries buckets:**
  - Every timeseries point has `bucket_start` (inclusive) and `bucket_end` (exclusive).
  - Execution buckets are 1-day or 7-day windows anchored at the range start. With `compare=true`, `previous_points[i]` lines up with `points[i]`.
  - Asset buckets (calendar months or weeks) are clipped to the range and flagged `partial` when the calendar bucket extends past it.
- **Flakiness** ([flakiness.py](backend/app/analytics/flakiness.py)):
  - The rate is status flips / (runs − 1), over each test's last N final-attempt pass/fail results.
  - A test is also flaky if it both passed and failed on the same `build_version`.
  - `rerun_to_pass_rate` = retried failures that later passed / retried failures.
  - Tests with fewer than `min_runs` results are returned with `low_confidence=true` and are excluded from the overall rate.
  - **Outage runs are excluded.** A run where more than `outage_fail_threshold_pct` (default 50) of its tests failed counts as an environment outage. It is left out of flakiness rates and same-build checks, but still counts everywhere else.
  - The number of runs excluded is returned as `params.outage_runs_excluded`. Override the threshold per request with `?outage_threshold_pct=`.
- **Regression** uses only jobs with `is_regression=true`.
  - If no job is nominated, endpoints return `{"configured": false, "message": "Nominate a regression job in Settings"}`.
  - Queue time is reported separately from duration.
  - `/parallelism` returns `available: false` until the agent count is known.
- **Asset reuse ratio:** tests and scenarios that use reusable assets / those where the flag is known. Unknown flags are reported separately.

### Authentication

v1 uses a single shared login.

| Endpoint | What it does |
|---|---|
| `POST /auth/login {"username", "password"}` | Sets the `tei_session` cookie: httpOnly, `SameSite=Lax`, and `Secure` when `APP_ENV=production`. The cookie holds an HS256 JWT that expires after 12 hours. Wrong credentials return 401. |
| `POST /auth/logout` | Clears the cookie. |
| `GET /auth/me` | Returns the current session. |

What needs a session:

- All `/api/*` routes and `GET /sync/status`.
- `POST /admin/sync`, which also accepts `X-Admin-Token: $ADMIN_TOKEN` for scripts.
- `/health` is the only public route.

```bash
docker compose exec api python -m app.collector.cli hash-password   # prompts twice; prints APP_PASSWORD_HASH='...'
```

Notes:

- **Frontend calls** must use `credentials: "include"` (fetch) or `withCredentials` (axios).
- **CORS** allows credentials, but only for the origins listed in `FRONTEND_ORIGINS`.
- **Logout is stateless.** The JWT is not revoked server-side; logout only clears the cookie. To end every session, rotate `JWT_SECRET`.

### Caching

These endpoints are cached in-process for 10 minutes:

- `flakiness/*`
- `executions/top-failing-tests`
- `executions/failure-categories`

How it behaves:

- **Cache key:** `(endpoint, tenant, normalized filters, endpoint params, latest successful sync_runs.id)`.
- **Invalidation:** a completed sync changes the key, so new data is never hidden behind the cache. Changing a flakiness setting also changes the key.
- **Scope:** the cache is per process; each uvicorn worker keeps its own.
- **Demo tenants** never sync, so after re-seeding, cached entries live until the TTL expires.

### Frontend contract

```bash
docker compose exec api python -m scripts.export_openapi          # writes frontend-contract/openapi.json
docker compose exec api python -m scripts.export_openapi --check  # exits 1 if it is stale
```

`tests/test_openapi_contract.py` fails when the committed schema no longer matches the code.

### Performance

```bash
docker compose exec -e BENCH_PASSWORD=... api python -m scripts.bench_api --range 90d   # logs in as APP_USERNAME; flags medians over 300 ms
```

Two covering indexes (migration `dashboard read indexes`) keep the heavy queries off the wide `test_results` heap rows, which carry raw JSONB:

- `test_results (run_id, test_case_id, retry_attempt) INCLUDE (status, failure_category, duration_seconds)`
- `user_activity_events (tenant_id, occurred_at) INCLUDE (...)`

"Final attempt" is computed with an index-only anti-join. The seed ends with `VACUUM ANALYZE` so index-only scans work right away.

### CORS

Development only. Set `FRONTEND_ORIGINS` to a comma-separated list of origins, for example `http://localhost:5173`. In production CORS is off entirely, because the image serves the SPA from the same origin.

`meta.filters_applied` is a typed object (`FiltersApplied`). `ignored` is always present and lists the filter params that the endpoint accepts but does not apply.

## Frontend (`frontend/`)

The frontend is built with Vite, React 18, TypeScript (strict), Tailwind, TanStack Query and Recharts. Built so far: the app shell, global filters, sign-in, the Snapshot page (4a) and the Executions page with run detail (4b).

```bash
cd frontend
npm install
npm run gen:api      # regenerates src/api/schema.d.ts from ../frontend-contract/openapi.json
npm run dev          # http://localhost:5173 (needs the API on :8000: docker compose up -d)
npm run lint && npm run build
npx playwright install chromium   # first run only
E2E_PASSWORD=... npm run e2e      # logs in as admin (E2E_USERNAME), writes screenshots to design/out/
```

- **Same origin, no API URL.** The client calls relative URLs (`/api/...`) with `credentials: "same-origin"`. In development, Vite proxies `/api`, `/auth`, `/sync`, `/admin` and `/health` to `localhost:8000`, so the httpOnly session cookie behaves exactly as it will in production, where FastAPI serves the built app. There is no `VITE_API_URL`.
- **Filters live in the URL.** They use the API's parameter names (`range`, `from`, `to`, `compare`, `project_ids`, `job_ids`, `environments`, `browsers`, `os`). They carry over when you switch pages and are part of every query key. A filter that none of the page's queries use (`meta.filters_applied.ignored`) is greyed out, with a "Not used on this page" tooltip.
- **Executions page state is in the URL too**, next to the filters: `granularity`, `breakdown`, `runs_page`, `runs_sort`, and the drill-down `test_case_id` + `test_status`. Every drill-down is a URL change, so it survives a reload and can be shared:
  - a timeseries bucket sets `range=custom&from=&to=` to that bucket and scrolls to the runs table;
  - a breakdown row adds its value to the matching global filter (trigger has no global filter, so it does not drill);
  - a top failing test sets `test_case_id` and `test_status=fail`;
  - a run row opens `/executions/runs/:id` with the same query string, and "Back to Executions" returns to it.
  Changing a filter resets `runs_page`.
- **Flakiness controls** (`min_runs`, `threshold_pct`, `last_n`, `outage_pct`) live in the URL only when they differ from Settings; "Reset to defaults" removes them. `flaky_by` picks the dimension. Hour of day uses the browser's time zone. The definition is on screen behind "How flakiness is calculated".
- **User Activity** (`/users`, drill-down `/users/:id`): `activity`, `dormant_days`, `never_active` live in the URL. A heatmap cell opens the user with that project filter. When `meta.data_source` is `unconfirmed`, Group 3 pages show a one-line banner; demo tenants rely on the "Demo data" pill.
- **Asset Building** (`/assets`): `assets_mode`, `sprint_days`, `stale_days` (absent = Settings), `stale_page`, `stale_sort` live in the URL. Cumulative mode uses weekly points for ranges up to 92 days. Asset types always use `--asset-*` colours (never green/red); the heatmap uses `--heat-1..5`.
- **Regression Time** (`/regression`) never guesses a job. With none nominated it links to `/settings#regression`. `regression_job` picks one nominated job (it overrides the global job filter on this page only) and `passed_only=true` keeps passed runs.
- **Settings** saves each card on its own (`PUT /api/settings` with only that card's fields). Regression job checkboxes call `PUT /api/jobs/{id}/regression` straight away (optimistic, rolled back on error).
- **Types come from the contract.** `src/api/types.ts` only aliases generated types. After any backend schema change, export the contract and run `npm run gen:api`.
- **Design tokens.** All colours are CSS variables in `src/styles/tokens.css`. Tailwind's default palette is replaced, so off-palette colours aren't available.

## Production image

One Docker image serves everything from one origin: the root [Dockerfile](Dockerfile) builds the frontend (`npm ci`, `gen:api`, `build`) in a Node stage, then copies `frontend/dist` into a Python 3.12 image next to the backend.

- `/assets/*`: hashed bundles, `Cache-Control: public, max-age=31536000, immutable`.
- Any other `GET` that is not a backend path returns `index.html` with `Cache-Control: no-cache`, so deep links such as `/flakiness?range=90d` or `/executions/runs/42` load on a hard refresh.
- Backend paths (`/api`, `/auth`, `/sync`, `/admin`, `/health`, `/docs`, `/openapi.json`) never fall back to HTML. An unknown `/api/...` path is a JSON 404.
- Start command ([backend/scripts/start.sh](backend/scripts/start.sh)): `alembic upgrade head`, then gunicorn with uvicorn workers on `0.0.0.0:$PORT`. `WEB_CONCURRENCY` defaults to 2. Proxy headers are trusted (`FORWARDED_ALLOW_IPS`, default `*`), so the client IP is the real one behind Render's proxy.

With `APP_ENV=production`:

- The app refuses to boot if `DATABASE_URL`, `JWT_SECRET`, `ENCRYPTION_KEY`, `APP_USERNAME` or `APP_PASSWORD_HASH` is missing or still an example value.
- The session cookie is `Secure`. `/docs`, `/redoc` and `/openapi.json` are off (JSON 404).
- CORS is off: the SPA is same-origin. `FRONTEND_ORIGINS` only matters in development.
- Logs are JSON lines (one structured line per request: method, path, status, duration, client IP).
- HSTS is sent. Every response also carries a self-only Content-Security-Policy, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` and `X-Frame-Options: DENY`.
- `POST /auth/login` is limited to 5 attempts per minute and 20 per hour per client IP (429 with `Retry-After`). The counters are stored in Postgres (`rate_limit_counters`), so the limit holds across workers and instances. The client IP is the `X-Forwarded-For` entry Render's proxy added (`FORWARDED_HOPS`), so a forged header can't reset it.

Run it locally like production, against the compose Postgres:

```bash
docker build -t test-execution-insights .
docker compose stop api        # frees port 8000; the db service keeps running
docker run --rm -p 8000:8000 --network 94_aacceq_assignmn_default --env-file .env \
  -e APP_ENV=production -e DATABASE_URL=postgresql+psycopg://insights:insights@db:5432/insights \
  test-execution-insights
# the network name is "<folder>_default"; check it with: docker network ls
```

Then check it:

```bash
SMOKE_USERNAME=admin SMOKE_PASSWORD='...' scripts/smoke.sh http://localhost:8000
cd frontend && E2E_BASE_URL=http://localhost:8000 E2E_PASSWORD='...' npm run e2e
```

The e2e suite signs in once per run (`e2e/global-setup.ts`) because of the login rate limit. Run `smoke.sh` after it: its last check uses up the limit for a minute.

## Deploy to Render

[render.yaml](render.yaml) is a Blueprint: a Docker web service (health check `/health`), a Postgres database wired in through `fromDatabase`, and an hourly cron job (`python -m app.collector.cli sync`) built from the same image.

1. **Push the repo to GitHub.** Nothing secret is committed: `.env` is ignored.
2. **Generate the secrets you will paste in step 3** (on your machine):

   ```bash
   # ENCRYPTION_KEY: keep a copy in your password manager. Losing it makes stored ACCELQ API keys unreadable.
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

   # APP_PASSWORD_HASH: prompts twice for the password (at least 12 characters).
   docker compose exec api python -m app.collector.cli hash-password
   # or, without the repo's containers:
   python -c "import bcrypt, getpass; print(bcrypt.hashpw(getpass.getpass().encode(), bcrypt.gensalt(12)).decode())"
   ```

   The CLI prints `APP_PASSWORD_HASH='$2b$12$...'`. In Render, paste only the hash, without the quotes.
3. **Render: New → Blueprint → pick the repo.** Render reads `render.yaml` and asks for the `sync: false` values:
   - `ENCRYPTION_KEY`: from step 2.
   - `APP_USERNAME`: the login name, e.g. `admin`.
   - `APP_PASSWORD_HASH`: from step 2.
   - `DEFAULT_TENANT_ID`: the tenant shown when a URL has no `?tenant_id=`. Use `1` for the demo seed; for a real tenant, use the id that `add-tenant` prints (see below). You can change it later.

   `JWT_SECRET` and `ADMIN_TOKEN` are generated by Render. The cron job reads the web service's secrets through `fromService`.
4. **Plans.**
   - Render cron jobs are a paid feature. On the free plan, delete the cron service in the dashboard (or from `render.yaml`) and use the GitHub Actions fallback below.
   - Free Postgres databases expire after 30 days.
5. **Optional: demo data.** The seed never runs by itself; in production it also needs `SEED_DEMO=true`.
   - Paid plans: open the web service's **Shell** and run `SEED_DEMO=true python -m scripts.seed`.
   - Free plan (no Shell): run it from your machine against the database's **External Database URL**:

     ```bash
     docker run --rm -e APP_ENV=production -e SEED_DEMO=true \
       -e DATABASE_URL='<External Database URL>' -e ENCRYPTION_KEY='<same key>' \
       -e JWT_SECRET='<from the dashboard>' -e APP_USERNAME=admin -e APP_PASSWORD_HASH='<hash>' \
       test-execution-insights python -m scripts.seed
     ```

     The seed prints the flaky-test count and the demo tenant id. Set `DEFAULT_TENANT_ID` to that id.
6. **Smoke test the deployment:**

   ```bash
   SMOKE_USERNAME=admin SMOKE_PASSWORD='...' scripts/smoke.sh https://<service>.onrender.com
   ```

   The first request may take up to a minute while a free instance wakes up.

### Scheduled sync without a Render cron job

[.github/workflows/sync.yml](.github/workflows/sync.yml) runs hourly at :17 and calls `POST /admin/sync` with the admin token. It first polls `/health` for up to four minutes, because a sleeping free instance needs time to wake, then retries the sync call.

In the GitHub repo, go to Settings → Secrets and variables → Actions and add:

- variable `INSIGHTS_BASE_URL`, e.g. `https://<service>.onrender.com`;
- secret `INSIGHTS_ADMIN_TOKEN`: the `ADMIN_TOKEN` value from the Render dashboard.

The job is skipped while the variable is unset. You can also run it by hand (workflow_dispatch).

### Switching to the real ACCELQ API

1. **Confirm the API contract.** Check the **TO CONFIRM WITH ACCELQ DOCS** block at the top of [client.py](backend/app/collector/client.py) against the official docs: the endpoint paths, auth header names and filter parameter names. Adjust `FIELD_MAP` and `STATUS_MAP` in [mapper.py](backend/app/collector/mapper.py) once you have seen real responses.
2. **Register the tenant and its projects** from the web service Shell, or with `docker run ... test-execution-insights` against the External Database URL. The API key is read from `$ACCELQ_API_KEY`, so it stays out of shell history, and is stored encrypted with `ENCRYPTION_KEY`.

   ```bash
   ACCELQ_API_KEY='...' python -m app.collector.cli add-tenant --name "Acme" \
     --base-url https://acme.accelq.com --user-id svc@acme --timezone Asia/Kolkata --build-version-key buildVersion
   python -m app.collector.cli add-project --tenant-id <id> --code PAY --name "Payments Portal"
   ```

3. **Switch the client.** Set `ACCELQ_CLIENT=http` on the web service and on the cron job, and set `DEFAULT_TENANT_ID` to the new tenant's id. Render redeploys.
4. **Load history once:** `python -m app.collector.cli backfill --from 2026-01-01 --to 2026-11-30 --tenant-id <id>`. After that the hourly sync (cron job or GitHub Actions) keeps it current.
5. **Nominate the regression jobs** in Settings → Regression jobs. Regression Time never guesses one.
