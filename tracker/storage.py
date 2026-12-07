"""Local JSON storage. Step 2 swaps this for DynamoDB behind the same two functions."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .models import Posting


def load(path: Path) -> dict[str, Posting]:
    if not path.exists():
        return {}
    rows = json.loads(path.read_text())
    return {r["key"]: Posting.from_dict(r) for r in rows}


def merge(existing: dict[str, Posting], fetched: list[Posting]) -> tuple[dict[str, Posting], list[Posting]]:
    """Add fetched postings to the store. Returns (updated store, postings never seen before)."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    store = dict(existing)
    new = []
    for p in fetched:
        old = store.get(p.key)
        if old is None:
            p.first_seen = now
            new.append(p)
        else:
            p.first_seen = old.first_seen
        store[p.key] = p
    return store, new


def save(path: Path, store: dict[str, Posting]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted((p.to_dict() for p in store.values()), key=lambda r: r["first_seen"], reverse=True)
    path.write_text(json.dumps(rows, indent=1, ensure_ascii=False))


CSV_FIELDS = ["first_seen", "company", "title", "location", "department", "posted_at", "url", "source"]


def write_csv(path: Path, postings: list[Posting]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        for p in sorted(postings, key=lambda p: (p.first_seen, p.company), reverse=True):
            w.writerow(p.to_dict())
