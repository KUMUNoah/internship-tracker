"""Discover which company job boards to poll, instead of listing them by hand.

The community-maintained SimplifyJobs internship list links each posting to its
company's job board. Those URLs contain the board ID we need, e.g.

    https://job-boards.greenhouse.io/stripe/jobs/123   -> ("greenhouse", "stripe")
    https://jobs.lever.co/palantir/abc/apply          -> ("lever", "palantir")
    https://jobs.ashbyhq.com/openai/def/application   -> ("ashby", "openai")

We use the list only to find *boards*, then poll those boards ourselves. That way
new postings show up as soon as the company publishes them, not when the list
gets updated.
"""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

from .sources import _get_json

SIMPLIFY_URL = ("https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/"
                "dev/.github/scripts/listings.json")

# US hosts only: EU/ANZ boards are served from different API domains.
_GREENHOUSE_HOSTS = {"job-boards.greenhouse.io", "boards.greenhouse.io"}
_LEVER_HOSTS = {"jobs.lever.co"}
_ASHBY_HOSTS = {"jobs.ashbyhq.com"}


def board_from_url(url: str) -> tuple[str, str] | None:
    """Return (source, board_id) for a job-board URL, or None if we can't poll it."""
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    parts = [unquote(p) for p in u.path.split("/") if p]
    if host in _GREENHOUSE_HOSTS:
        if parts[:1] == ["embed"]:
            # Embed links carry the board in ?for=...; ones with only ?token= don't name it.
            board = parse_qs(u.query).get("for", [""])[0]
            return ("greenhouse", board) if board else None
        return ("greenhouse", parts[0]) if parts else None
    if host in _LEVER_HOSTS and parts:
        return ("lever", parts[0])
    if host in _ASHBY_HOSTS and parts:
        return ("ashby", parts[0])
    return None


def boards_from_listings(listings: list[dict]) -> list[tuple[str, str]]:
    """Unique (source, board_id) pairs, deduped case-insensitively, in first-seen order."""
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    for item in listings:
        b = board_from_url(item.get("url", ""))
        if b:
            seen.setdefault((b[0], b[1].lower()), b)
    return list(seen.values())


def discover_boards(url: str = SIMPLIFY_URL) -> list[tuple[str, str]]:
    """Download the list (~14 MB) and return its boards. The big list is freed on return."""
    return boards_from_listings(_get_json(url, timeout=60))


def merge_boards(*groups: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Combine board lists (e.g. hand-picked + discovered) without duplicates."""
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    for group in groups:
        for src, board in group:
            seen.setdefault((src, board.lower()), (src, board))
    return list(seen.values())
