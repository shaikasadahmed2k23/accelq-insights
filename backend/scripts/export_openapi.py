"""Write the OpenAPI schema the frontend generates its TypeScript types from.

    python -m scripts.export_openapi [--out ../frontend-contract/openapi.json] [--check]

--check exits 1 if the file on disk differs from the current schema (useful in CI).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.main import app

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "frontend-contract" / "openapi.json"


def render() -> str:
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    schema = render()
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if current != schema:
            print(f"{args.out} is out of date; run: python -m scripts.export_openapi", file=sys.stderr)
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(schema, encoding="utf-8", newline="\n")
    paths = json.loads(schema)["paths"]
    print(f"Wrote {args.out} ({len(paths)} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
