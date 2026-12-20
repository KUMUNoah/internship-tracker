"""Decide which postings are internships, and optionally narrow by location."""

from __future__ import annotations

import re

from .models import Posting

# \b keeps "Internal Tools" and "International" from matching.
# "Student worker" covers part-time student roles (e.g. Zoox) that never say "intern".
_INTERN = re.compile(
    r"\b(intern|interns|internship|internships|co-?op|student workers?)\b", re.I)

# Roles that say "intern" but aren't what we want.
_EXCLUDE = re.compile(r"\b(postdoc|mba|law|legal intern)\b", re.I)

# PhD roles are excluded only when they're PhD-only: "BS/MS/PhD" still lists bachelor's.
_PHD = re.compile(r"\b(phd|doctoral)\b", re.I)
_UNDERGRAD = re.compile(r"\b(bs|ba|bachelors?|bachelor's|undergrad|undergraduate)\b|\bb\.s\.", re.I)

CALIFORNIA_HINTS = (
    "california", "san francisco", "sf bay", "bay area", "los angeles",
    "san jose", "palo alto", "mountain view", "menlo park", "sunnyvale", "santa clara",
    "san mateo", "redwood city", "irvine", "san diego", "oakland", "foothill ranch",
    "costa mesa", "santa monica", "cupertino", "south san francisco",
)

_CA_STATE = re.compile(r"\bca\b")    # whole word, so "Canada" doesn't count as California
# "CA" is also Canada's country code, hence the provinces.
_NON_US = re.compile(r"\b(canada|ontario|quebec|british columbia|alberta|on|bc|qc|ab|ireland|united kingdom|uk|"
                     r"england|germany|france|spain|portugal|netherlands|poland|romania|serbia|sweden|denmark|"
                     r"switzerland|israel|india|singapore|japan|korea|china|taiwan|australia|brazil|mexico|"
                     r"colombia|argentina|philippines|emea|apac|latam|europe)\b")


def is_internship(p: Posting, include_phd: bool = False) -> bool:
    commitment = (p.extra.get("commitment") or p.extra.get("employmentType") or "").lower()
    looks_intern = bool(_INTERN.search(p.title)) or commitment == "intern"
    if not looks_intern:
        return False
    if _EXCLUDE.search(p.title):
        return False
    if not include_phd and _PHD.search(p.title) and not _UNDERGRAD.search(p.title):
        return False
    return True


def matches_location(p: Posting, terms: list[str]) -> bool:
    """True if any term appears in the location (case-insensitive). Empty terms = everything.

    The special term "california" expands to common CA city names.
    Remote postings always match, since you can do them from anywhere.
    """
    if not terms:
        return True
    # Check each place separately: "San Francisco, CA; Toronto, Canada" is one posting, two places.
    for place in re.split(r"[;|\u2022]", p.location.lower()):
        if "remote" in place and not _NON_US.search(place):
            return True
        for t in terms:
            t = t.lower().strip()
            if t in ("california", "ca"):
                if any(h in place for h in CALIFORNIA_HINTS) or (
                        _CA_STATE.search(place) and not _NON_US.search(place)):
                    return True
            elif t in place:
                return True
    return False
