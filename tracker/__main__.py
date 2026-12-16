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
from .sources import fetch_board, fetch_details

ROOT = Path(__file__).resolve().parent.parent


def load_companies(path: Path) -> list[tuple[str, str]]:
    cfg = json.loads(path.read_text())
    return [(src, co) for src, cos in cfg.items() for co in cos]


def _fetch_matching(src: str, co: str, locations: list[str]) -> tuple[int, list[Posting]]:
    """Runs inside a worker thread: fetch one board, filter, then fetch details for the keepers.

    Filtering here (not in the main thread) means the full board list is dropped as soon
    as this returns, and descriptions are only downloaded for postings we keep.
    """
    postings = fetch_board(src, co)
    keep = [p for p in postings if is_internship(p) and matches_location(p, locations)]
    for p in keep:
        try:
            fetch_details(p)
        except Exception:  # a missing description shouldn't drop the posting
            pass
    return len(postings), keep


def collect(boards: list[tuple[str, str]], workers: int = 32,
            locations: list[str] | None = None) -> tuple[list[Posting], dict]:
    """Fetch all boards in parallel. Returns (matching internship postings, per-board stats)."""
    locations = locations or []
    interns: list[Posting] = []
    stats: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_fetch_matching, src, co, locations): (src, co) for src, co in boards}
        for fut in as_completed(futures):
            src, co = futures[fut]
            name = f"{src}:{co}"
            try:
                total, found = fut.result()
            except Exception as e:  # one bad board shouldn't sink the run
                stats[name] = {"error": f"{type(e).__name__}: {e}"}
                continue
            interns.extend(found)
            stats[name] = {"total": total, "internships": len(found)}
    return interns, stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Collect internship postings from public job boards.")
    ap.add_argument("--companies", type=Path, default=ROOT / "companies.json")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--location", action="append", default=[],
                    help='Keep only these locations (repeatable). "california" expands to CA cities.')
    ap.add_argument("--store", choices=["local", "dynamo"], default="local",
                    help="Where to save postings: local JSON files or DynamoDB.")
    ap.add_argument("--discover", action="store_true",
                    help="Also poll every board found in the SimplifyJobs internship list.")
    ap.add_argument("--workers", type=int, default=32,
                    help="Boards fetched in parallel (the work is network-bound).")
    args = ap.parse_args(argv)

    t0 = time.time()
    boards = load_companies(args.companies)
    if args.discover:
        from .discovery import discover_boards, merge_boards
        boards = merge_boards(boards, discover_boards())
        print(f"Discovered {len(boards)} boards in {time.time() - t0:.1f}s")
    interns, stats = collect(boards, workers=args.workers, locations=args.location)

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
    # With hundreds of discovered boards, some will be dead (404); summarize instead of flooding.
    for name, err in sorted(errors.items())[:15]:
        print(f"  ! {name}: {err}", file=sys.stderr)
    if len(errors) > 15:
        print(f"  ! ... and {len(errors) - 15} more board errors", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
