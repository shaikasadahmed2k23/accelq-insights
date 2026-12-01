"""Time every dashboard GET endpoint against a running API.

    python -m scripts.bench_api [--base-url http://localhost:8000] [--range 90d] [--repeat 5]

Logs in first (--username/--password, defaulting to $APP_USERNAME / $BENCH_PASSWORD). Uses the
server's DEFAULT_TENANT_ID. Each endpoint gets one warm-up request (which also fills the response
cache for cached endpoints), so cached endpoints report warm-cache latency. Prints the median and max latency per endpoint, and exits 1
if any request fails or any median exceeds --budget-ms (default 300).
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time

import httpx

ENDPOINTS: list[str] = [
    "/api/meta/filters",
    "/api/snapshot",
    "/api/executions/summary?compare=true",
    "/api/executions/timeseries?granularity=day&compare=true",
    "/api/executions/timeseries?granularity=week&compare=true",
    "/api/executions/breakdown?by=project",
    "/api/executions/breakdown?by=job",
    "/api/executions/breakdown?by=environment",
    "/api/executions/breakdown?by=browser",
    "/api/executions/breakdown?by=os",
    "/api/executions/breakdown?by=trigger",
    "/api/executions/top-failing-tests?limit=20",
    "/api/executions/failure-categories",
    "/api/executions/queue",
    "/api/runs?page=1&page_size=50",
    "/api/runs?page=3&page_size=50&sort=-duration_seconds&status=failed",
    "/api/runs/{run_id}",
    "/api/flakiness/summary",
    "/api/flakiness/tests?limit=20",
    "/api/flakiness/by-dimension?by=environment",
    "/api/flakiness/by-dimension?by=browser",
    "/api/flakiness/by-dimension?by=hour_of_day",
    "/api/regression/summary",
    "/api/regression/summary?pass_only=true",
    "/api/regression/trend",
    "/api/regression/slowest-tests?limit=20",
    "/api/regression/parallelism",
    "/api/users/active",
    "/api/users/heatmap",
    "/api/users/leaderboard",
    "/api/users/dormant?days=30",
    "/api/users/{user_id}",
    "/api/assets/summary",
    "/api/assets/timeseries?mode=cumulative",
    "/api/assets/timeseries?mode=monthly",
    "/api/assets/by-creator",
    "/api/assets/velocity?sprint_days=14",
    "/api/assets/reuse-ratio",
    "/api/assets/stale",
    "/api/assets/maintenance",
    "/api/views",
    "/api/views/{view_slug}",
    "/api/settings",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--range", default="90d", dest="range_key")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--budget-ms", type=float, default=300.0)
    parser.add_argument("--username", default=os.environ.get("APP_USERNAME"))
    parser.add_argument("--password", default=os.environ.get("BENCH_PASSWORD"))
    args = parser.parse_args()
    if not args.username or not args.password:
        parser.error("set --username/--password (or APP_USERNAME and BENCH_PASSWORD)")

    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        login = client.post("/auth/login", json={"username": args.username, "password": args.password})
        login.raise_for_status()
        ids = {
            "run_id": client.get("/api/runs?page_size=1&range=90d").json()["data"]["items"][0]["id"],
            "user_id": client.get("/api/users/leaderboard?limit=1&range=90d").json()["data"][0]["user_id"],
            "view_slug": client.get("/api/views").json()["data"][0]["slug"],
        }
        failures = 0
        print(f"{'endpoint':<66}{'status':>7}{'median ms':>11}{'max ms':>9}  cached")
        for template in ENDPOINTS:
            path = template.format(**ids)
            sep = "&" if "?" in path else "?"
            url = f"{path}{sep}range={args.range_key}"
            timings: list[float] = []
            code = 0
            cold_start = time.perf_counter()
            client.get(url)  # warm-up (and cache fill)
            cold_ms = (time.perf_counter() - cold_start) * 1000
            was_cached = False
            for _ in range(args.repeat):
                start = time.perf_counter()
                response = client.get(url)
                timings.append((time.perf_counter() - start) * 1000)
                code = response.status_code
                was_cached = bool(response.json().get("meta", {}).get("cached"))
            median = statistics.median(timings)
            flag = "" if code == 200 and median <= args.budget_ms else "  <-- !"
            failures += bool(flag)
            cache_note = f"  yes (cold {cold_ms:.0f} ms)" if was_cached else ""
            print(f"{path:<66}{code:>7}{median:>11.1f}{max(timings):>9.1f}{cache_note}{flag}")
    print(f"\n{len(ENDPOINTS)} endpoints, range={args.range_key}, {args.repeat} timed requests each, budget {args.budget_ms:.0f} ms")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
