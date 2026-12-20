"""Daily Lambda: email the AI/ML and SWE internships first seen in the last 24 hours, through SNS."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import boto3

from .postings_view import list_postings

LIMIT = 60      # SNS messages are capped at 256 KB


def build_digest(postings: list[dict]) -> tuple[str, str] | None:
    relevant = [p for p in postings if p["category"] != "Other"]
    if not relevant:
        return None
    lines = []
    for cat in ("AI/ML", "SWE"):
        group = [p for p in relevant[:LIMIT] if p["category"] == cat]
        if group:
            lines.append(f"{cat}\n")
            lines += [f"{p['company']}: {p['title']}\n  {p.get('location', '')}\n  {p['url']}\n" for p in group]
    if len(relevant) > LIMIT:
        lines.append(f"...and {len(relevant) - LIMIT} more on the dashboard.")
    return f"{len(relevant)} new AI/ML and SWE internships", "\n".join(lines)


def handler(event, context):
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    postings = list_postings(since)
    digest = build_digest(postings)
    if digest:
        boto3.client("sns").publish(TopicArn=os.environ["TOPIC_ARN"], Subject=digest[0], Message=digest[1])
    summary = {"new_postings": len(postings), "sent": bool(digest)}
    print(json.dumps(summary))
    return summary
