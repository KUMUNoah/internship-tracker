"""Fetchers for public job-board APIs (no login, no scraping).

Each fetcher downloads one company's board and returns a list of Posting.
Parsing is split from fetching so it can be unit-tested with sample JSON.

Uses only the standard library so the same code runs unchanged in AWS Lambda.
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from datetime import datetime, timezone

from .models import Posting

USER_AGENT = "internship-tracker/0.1"
TIMEOUT_S = 20


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.load(resp)


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def html_to_text(raw: str) -> str:
    """Greenhouse returns HTML that is itself HTML-escaped; unescape, strip tags, squash spaces."""
    if not raw:
        return ""
    text = html.unescape(html.unescape(raw))
    text = _TAG.sub(" ", text)
    return _WS.sub(" ", text).strip()


# ---------------------------------------------------------------- Greenhouse

def greenhouse_url(company: str) -> str:
    # No ?content=true: the board listing is titles/locations only (much smaller).
    # Descriptions are fetched per job, only for postings that pass the filters.
    return f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs"


def greenhouse_job_url(company: str, job_id: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs/{job_id}"


def parse_greenhouse(company: str, data: dict) -> list[Posting]:
    out = []
    for j in data.get("jobs", []):
        depts = j.get("departments") or []
        out.append(Posting(
            source="greenhouse",
            company=company,
            job_id=str(j["id"]),
            title=j.get("title", "").strip(),
            location=(j.get("location") or {}).get("name", ""),
            url=j.get("absolute_url", ""),
            department=depts[0]["name"] if depts else "",
            posted_at=j.get("first_published") or j.get("updated_at") or "",
            description=html_to_text(j.get("content", "")),
        ))
    return out


# --------------------------------------------------------------------- Lever

def lever_url(company: str) -> str:
    return f"https://api.lever.co/v0/postings/{company}?mode=json"


def parse_lever(company: str, data: list) -> list[Posting]:
    out = []
    for j in data:
        cats = j.get("categories") or {}
        created_ms = j.get("createdAt")
        posted = (
            datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc).isoformat()
            if created_ms else ""
        )
        locs = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        out.append(Posting(
            source="lever",
            company=company,
            job_id=j["id"],
            title=j.get("text", "").strip(),
            location="; ".join(locs),
            url=j.get("hostedUrl", ""),
            department=cats.get("team", ""),
            posted_at=posted,
            description=_WS.sub(" ", j.get("descriptionPlain", "")).strip(),
            extra={"commitment": cats.get("commitment", "")},
        ))
    return out


# --------------------------------------------------------------------- Ashby

def ashby_url(company: str) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{company}"


def parse_ashby(company: str, data: dict) -> list[Posting]:
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location", "")] + [
            s.get("location", "") for s in (j.get("secondaryLocations") or [])
        ]
        out.append(Posting(
            source="ashby",
            company=company,
            job_id=j["id"],
            title=j.get("title", "").strip(),
            location="; ".join(l for l in locs if l),
            url=j.get("jobUrl", ""),
            department=j.get("department", "") or "",
            posted_at=j.get("publishedAt", "") or "",
            description=_WS.sub(" ", j.get("descriptionPlain", "") or "").strip(),
            extra={"employmentType": j.get("employmentType", "")},
        ))
    return out


# ------------------------------------------------------------------ dispatch

SOURCES = {
    "greenhouse": (greenhouse_url, parse_greenhouse),
    "lever": (lever_url, parse_lever),
    "ashby": (ashby_url, parse_ashby),
}


def fetch_board(source: str, company: str) -> list[Posting]:
    url_fn, parse_fn = SOURCES[source]
    return parse_fn(company, _get_json(url_fn(company)))


def fetch_details(p: Posting) -> None:
    """Fill in the description for a posting whose board listing didn't include one.

    Only Greenhouse needs this; Lever and Ashby listings already carry descriptions.
    """
    if p.source == "greenhouse" and not p.description:
        job = _get_json(greenhouse_job_url(p.company, p.job_id))
        p.description = html_to_text(job.get("content", ""))
