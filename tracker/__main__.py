"""Step 1: fetch every board, keep the internships, report what's new.

    python -m tracker                       # all locations
    python -m tracker --location california # CA (+ remote) only
    python -m tracker --location "new york" --location seattle

`collect()` holds the core logic with no file I/O, so in step 2 the Lambda
handler just calls it and writes to DynamoDB instead of JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import storage
from .filters import is_internship, matches_location
from .models import Posting
from .sources import fetch_board

ROOT = Path(__file__).resolve().parent.parent


def load_companies(path: Path) -> list[tuple[str, str]]:
    cfg = json.loads(path.read_text())
    return [(src, co) for src, cos in cfg.items() for co in cos]


def collect(boards: list[tuple[str, str]], workers: int = 8) -> tuple[list[Posting], dict]:
    """Fetch all boards in parallel. Returns (internship postings, per-board stats)."""
    interns: list[Posting] = []
    stats: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_board, src, co): (src, co) for src, co in boards}
        for fut in as_completed(futures):
            src, co = futures[fut]
            name = f"{src}:{co}"
            try:
                postings = fut.result()
            except Exception as e:  # one bad board shouldn't sink the run
                stats[name] = {"error": f"{type(e).__name__}: {e}"}
                continue
            found = [p for p in postings if is_internship(p)]
            interns.extend(found)
            stats[name] = {"total": len(postings), "internships": len(found)}
    return interns, stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Collect internship postings from public job boards.")
    ap.add_argument("--companies", type=Path, default=ROOT / "companies.json")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--location", action="append", default=[],
                    help='Keep only these locations (repeatable). "california" expands to CA cities.')
    ap.add_argument("--store", choices=["local", "dynamo"], default="local",
                    help="Where to save postings: local JSON files or DynamoDB.")
    args = ap.parse_args(argv)

    boards = load_companies(args.companies)
    t0 = time.time()
    interns, stats = collect(boards)
    interns = [p for p in interns if matches_location(p, args.location)]

    if args.store == "dynamo":
        from . import storage_dynamo
        new = storage_dynamo.save_postings(interns)
        store = {p.key: p for p in interns}
    else:
        db_path = args.data / "postings.json"
        store, new = storage.merge(storage.load(db_path), interns)
        storage.save(db_path, store)
        storage.write_csv(args.data / "internships.csv", list(store.values()))

    errors = {k: v["error"] for k, v in stats.items() if "error" in v}
    scanned = sum(v.get("total", 0) for v in stats.values())
    print(f"Scanned {scanned} postings on {len(stats) - len(errors)}/{len(boards)} boards "
          f"in {time.time() - t0:.1f}s")
    print(f"Internships matched: {len(interns)}  |  new since last run: {len(new)}  |  stored: {len(store)}")
    for p in sorted(new, key=lambda p: p.company)[:40]:
        print(f"  NEW  {p.company:<12} {p.title[:60]:<60}  {p.location[:40]}")
    if len(new) > 40:
        print(f"  ... and {len(new) - 40} more (see data/internships.csv)")
    for name, err in sorted(errors.items()):
        print(f"  ! {name}: {err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
