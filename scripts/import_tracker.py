"""One-time import of submitted applications from Job_Applications_Tracker.xlsx into DynamoDB.

    python scripts/import_tracker.py ../Job_Applications_Tracker.xlsx            # dry run
    python scripts/import_tracker.py ../Job_Applications_Tracker.xlsx --write

Safe to re-run: an application that already exists is left alone.
"""
import argparse
import collections
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import applications as store  # noqa: E402

STATUS = {"Applied": "Applied", "Interviewing": "Interview", "Offer": "Offer", "Rejected": "Rejected"}


def read(path):
    rows = openpyxl.load_workbook(path, read_only=True, data_only=True)["Tracker"].iter_rows(values_only=True)
    header = next(rows)
    for row in rows:
        r = dict(zip(header, row))
        if not r["Company"] or not r["Role"] or r["Status"] not in STATUS:
            continue
        applied = r["Date Applied"]
        at = applied.strftime("%Y-%m-%dT00:00:00+00:00") if hasattr(applied, "strftime") else ""
        link = str(r["Apply Link"] or "")
        status = STATUS[r["Status"]]
        yield {"id": store.app_id(r["Company"], r["Role"]), "company": str(r["Company"]), "role": str(r["Role"]),
               "location": r["Location"], "type": r["Type"], "url": link if link.startswith("https://") else None,
               "status": status, "applied_at": at or None, "updated_at": at,
               "history": [{"status": status, "at": at, "source": "spreadsheet", "note": ""}]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    apps = {a["id"]: a for a in read(args.xlsx)}
    print(len(apps), "applications:", dict(collections.Counter(a["status"] for a in apps.values())))
    if args.write:
        have = {a["id"] for a in store.list_applications()}
        new = [a for i, a in apps.items() if i not in have]
        for a in new:
            store.save(a)
        print("added", len(new), "| already there", len(apps) - len(new))
