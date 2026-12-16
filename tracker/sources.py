"""Fetchers for public job-board APIs (no login, no scraping).

Each fetcher downloads one company's board and returns a list of Posting.
Parsing is split from fetching so it can be unit-tested with sample JSON.

Uses only the standard library so the same code runs unchanged in AWS Lambda.
"""

from __future__ import annotations

import html
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

from .models import Posting

USER_AGENT = "internship-tracker/0.1"
TIMEOUT_S = 20

# Politeness: at most this many requests in flight to any one host (e.g. Greenhouse),
# however many worker threads there are. Without it, ~1,000 boards from one AWS IP
# trip Greenhouse's rate limit (HTTP 429).
PER_HOST_LIMIT = 8
_host_slots: defaultdict[str, threading.BoundedSemaphore] = defaultdict(
    lambda: threading.BoundedSemaphore(PER_HOST_LIMIT))
_host_slots_lock = threading.Lock()

RETRY_STATUS = {429, 502, 503, 504}   # temporary: worth retrying. 404 is permanent: don't.
MAX_ATTEMPTS = 5


def _slot(url: str) -> threading.BoundedSemaphore:
    with _host_slots_lock:   # defaultdict creation isn't atomic across threads
        return _host_slots[urlparse(url).hostname or ""]


def _backoff_seconds(attempt: int, retry_after: str | None) -> float:
    """Honor the server's Retry-After if it gives seconds; else exponential backoff + jitter."""
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after), 30.0)
    return min(2 ** attempt, 16) + random.uniform(0, 1)   # 1-2s, 2-3s, 4-5s, 8-9s


def _get_json(url: str, timeout: float = TIMEOUT_S):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(MAX_ATTEMPTS):
        try:
            with _slot(url):   # the slot is held only during the request, not while sleeping
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == MAX_ATTEMPTS - 1:
                raise
            time.sleep(_backoff_seconds(attempt, e.headers.get("Retry-After")))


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
    return f"https://boards-api.greenhouse.io/v1/boards/{quote(company, safe='')}/jobs"


def greenhouse_job_url(company: str, job_id: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{quote(company, safe='')}/jobs/{job_id}"


def parse_greenhouse(company: str, data: dict) -> list[Posting]:
    out = []
    for j in data.get("jobs", []):
        depts = j.get("departments") or []
        out.append(Posting(
            source="greenhouse",
            company=company,
            job_id=str(j["id"]),
            title=html.unescape(j.get("title", "")).strip(),
            location=(j.get("location") or {}).get("name", ""),
            url=j.get("absolute_url", ""),
            department=depts[0]["name"] if depts else "",
            posted_at=j.get("first_published") or j.get("updated_at") or "",
            description=html_to_text(j.get("content", "")),
        ))
    return out


# --------------------------------------------------------------------- Lever

def lever_url(company: str) -> str:
    return f"https://api.lever.co/v0/postings/{quote(company, safe='')}?mode=json"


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
    return f"https://api.ashbyhq.com/posting-api/job-board/{quote(company, safe='')}"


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
