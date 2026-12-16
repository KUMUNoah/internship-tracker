"""AWS Lambda entry point. Lambda calls handler(event, context).)"""

from __future__ import annotations

import json

from . import storage_dynamo
from .__main__ import ROOT, collect, load_companies

def handler(event, context):
    locations = event.get("locations", [])
    
    boards = load_companies(ROOT / "companies.json")
    interns, stats = collect(boards, locations=locations)
    new = storage_dynamo.save_postings(interns)
    
    errors = {k: v["error"] for k, v in stats.items() if "error" in v}
    summary = {"matched": len(interns), "new": len(new), "board_errors": errors,
                              "new_titles": [f"{p.company}: {p.title}" for p in new][:20]}
    print(json.dumps(summary))
    return summary