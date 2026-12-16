"""AWS Lambda entry point. Lambda calls handler(event, context).

Event fields (all optional):
    locations: ["california"]   keep only these locations (remote always kept)
    discover:  true             also poll boards found in the SimplifyJobs list (default true)
"""

from __future__ import annotations

import json
from collections import Counter

from . import storage_dynamo
from .__main__ import ROOT, collect, load_companies
from .discovery import discover_boards, merge_boards


def handler(event, context):
    locations = event.get("locations", [])

    boards = load_companies(ROOT / "companies.json")
    discovered = 0
    if event.get("discover", True):
        found = discover_boards()
        discovered = len(found)
        boards = merge_boards(boards, found)

    interns, stats = collect(boards, locations=locations)
    new = storage_dynamo.save_postings(interns)

    errors = {k: v["error"] for k, v in stats.items() if "error" in v}
    # Group errors by kind (e.g. "HTTP Error 404", "HTTP Error 429", "TimeoutError") so the
    # logs show *why* boards failed: dead boards vs rate limiting vs slow responses.
    kinds = Counter(e.split(": Not Found")[0].split(": Too Many")[0] for e in errors.values())
    non_404 = {k: v for k, v in sorted(errors.items()) if "404" not in v}
    summary = {"boards": len(boards), "discovered": discovered, "board_errors": len(errors),
               "error_kinds": dict(kinds.most_common()),
               "matched": len(interns), "new": len(new),
               "error_sample": dict(list(non_404.items())[:10]),
               "new_titles": [f"{p.company}: {p.title}" for p in new][:20]}
    print(json.dumps(summary))
    return summary
