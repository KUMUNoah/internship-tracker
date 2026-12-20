"""Decide what a job email means: which status, which company, which role.

Pure functions, no AWS and no network, so every rule can be unit-tested.
"""

from __future__ import annotations

import re

# Platforms that send mail for many companies: their domain says nothing about the company.
ATS_DOMAINS = ("greenhouse-mail.io", "greenhouse.io", "lever.co", "ashbyhq.com", "workablemail.com",
               "gem.com", "myworkday.com", "smartrecruiters.com", "icims.com", "jobvite.com",
               "applytojob.com", "hackerrankforwork.com", "codesignal.com", "oraclecloud.com")
# Marketing from assessment platforms, not invitations from an employer.
IGNORED_DOMAINS = ("hackerrankmail.com", "joinhandshake.com", "linkedin.com", "indeed.com")

_JOB = re.compile(
    r"your application|appl(?:y|ying|ied) (?:to|for)|application (?:for|to|confirmation)|"
    r"your interest in|your interview|coding challenge|online assessment|hiring team", re.I)

_REJECTED = re.compile(
    r"regret to inform|decided not to|not (?:to |be )?(?:mov(?:e|ing)|proceed(?:ing)?|progress(?:ing)?) forward|"
    r"(?:not|n't) (?:be )?(?:mov(?:e|ing)|proceed(?:ing)?) (?:forward|ahead)|"
    r"not (?:to )?(?:proceed|continue)|no longer (?:under consideration|being considered)|"
    r"(?:mov(?:e|ed|ing) forward|proceed(?:ing)?|progress|continue) with (?:other|another|different|candidates)|"
    r"pursue other (?:candidates|applicants)|(?:role|position)\b[^.]{0,80}(?:has been|is|was) (?:now )?(?:filled|closed)|"
    r"not (?:been )?(?:selected|successful)|unfortunately", re.I)
# "Unfortunately we can't reply to everyone" appears in ordinary confirmations.
_NOT_REALLY_REJECTED = re.compile(r"respond to (?:every|each|all)|reply to (?:every|each|all)|high volume", re.I)
_OFFER = re.compile(r"(?:pleased|excited|thrilled|happy) to (?:offer you|extend)|offer letter|"
                    r"extend(?:ing)? (?:you )?an offer", re.I)
_ASSESSMENT = re.compile(
    r"(?:online|technical|coding|hackerrank|codesignal)[^.]{0,60}(?:assessment|challenge|test)\b|"
    r"take[- ]home (?:assignment|assessment|project)|invited to take this challenge", re.I)
_INTERVIEW = re.compile(
    r"schedule (?:a|an|your|some)\b[^.]{0,40}(?:interview|call|chat|time)|invite you to (?:a|an)?[^.]{0,30}interview|"
    r"interview (?:invitation|confirmation|confirmed|scheduled)|(?:phone|recruiter) screen|"
    r"your (?:upcoming )?interview (?:with|is)", re.I)
_APPLIED = re.compile(
    r"(?:received|receipt of) your application|application (?:has been|was|is) (?:received|submitted|in\b)|"
    r"thank(?:s| you)[^.!]{0,40}(?:applying|your application|submitting)|application confirmation|"
    r"your interest in|under review|reviewing (?:all )?applications", re.I)
_CONDITIONAL = re.compile(r"\b(?:if|should (?:we|you|your)|in the event|whether)\b", re.I)


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _domain_in(sender: str, domains: tuple[str, ...]) -> bool:
    d = sender.rsplit("@", 1)[-1].lower().strip("> ")
    return any(d == x or d.endswith("." + x) for x in domains)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n{2,}", text) if s.strip()]


def classify(sender: str, subject: str, body: str) -> str | None:
    """Return Applied / Assessment / Interview / Offer / Rejected, or None if not a job update."""
    if _domain_in(sender, IGNORED_DOMAINS):
        return None
    text = f"{subject}.\n\n{body[:4000]}".replace("\u2019", "'")
    if not (_JOB.search(text) or _domain_in(sender, ATS_DOMAINS)):
        return None
    sentences = _sentences(text)
    # Rejection first: rejections also say "thank you for applying" and "your interview".
    if any(_REJECTED.search(s) and not _NOT_REALLY_REJECTED.search(s) and not _CONDITIONAL.search(s)
           for s in sentences):
        return "Rejected"
    # "If you are selected, we'll schedule an interview" is a hypothetical, not an interview.
    firm = " ".join(s for s in sentences if not _CONDITIONAL.search(s))
    for status, rx in (("Offer", _OFFER), ("Assessment", _ASSESSMENT),
                       ("Interview", _INTERVIEW), ("Applied", _APPLIED)):
        if rx.search(firm):
            return status
    return None


# -------------------------------------------------------------- company / role

_NAME_SUFFIX = re.compile(r"(?:'s)?\s+(?:hiring|talent|recruiting|recruitment|careers|people)\b.*$", re.I)
_SUBJECT_COMPANY = [re.compile(p) for p in (
    r"[Aa]pplying (?:to|at) (?!the )([^!|.,]+)", r"application (?:to|with|at) ([^!|.,]+?)(?: - .*)?$",
    r"[Uu]pdate from (.+?)(?: on your .*)?$", r"[Cc]onfirmation - (.+)$",
    r" at ([A-Z][^!|.,]+)", r"interest in (?!the )([^!|.,]+)", r"^([^|]+) \| ")]


def extract_company(sender: str, display_name: str, subject: str) -> str:
    name = _NAME_SUFFIX.sub("", display_name or "").strip(" \"'")
    if name and "@" not in name and not re.search(r"no.?reply|notification", name, re.I):
        return name
    for rx in _SUBJECT_COMPANY:
        m = rx.search(subject)
        if m:
            return m.group(1).strip(" -:")
    if not _domain_in(sender, ATS_DOMAINS):
        return sender.rsplit("@", 1)[-1].split(".")[-2].capitalize()
    return ""


_BODY_COMPANY = re.compile(r"\b(?:at|joining) ([A-Z][\w&]*(?: [A-Z][\w&]*){0,3})")


def resolve_company(sender: str, display_name: str, subject: str, body: str, apps: list[dict]) -> str:
    """Prefer a company already being tracked; otherwise the best name the email gives us."""
    guess = extract_company(sender, display_name, subject)
    for a in apps:
        if same_company(guess, a["company"]):
            return a["company"]
    text = f"{subject}\n{body[:800]}"
    known = [a["company"] for a in apps if len(a["company"]) >= 3
             and re.search(rf"(?<!\w){re.escape(a['company'])}(?!\w)", text)]
    if known:
        return max(known, key=len)
    m = _BODY_COMPANY.search(body[:800])
    return guess or (m.group(1) if m else "")


_ROLE_WORD = re.compile(r"engineer|developer|scientist|intern\b|internship|analyst|research|designer|"
                        r"manager|programmer|technical staff|machine learning|software", re.I)
_ROLE = [re.compile(p, re.I | re.S) for p in (
    r"(?:for|to|in) (?:the|our) ([^.!\n]{4,140}?)\s*(?:role|position|opening)\b",
    r"application for (?:the )?([^.!\n]{4,140}?)(?:, and| and (?:will|are)|[.!\n]|$)",
    r"invite[^.]{0,80}next step[^:]*: the ([^.\n]{4,100}?) assessment")]


def extract_role(subject: str, body: str) -> str:
    for text in (subject, body[:1500]):
        for rx in _ROLE:
            for m in rx.finditer(text.replace("*", "")):
                role = " ".join(m.group(1).split())
                if _ROLE_WORD.search(role):
                    return role
    m = re.search(r"(?: \| | - )([^|]+)$", subject)   # "Workshop | Software Engineer Intern"
    return m.group(1).strip() if m and _ROLE_WORD.search(m.group(1)) else ""


# ------------------------------------------------------------------- matching

_NOISE = {"the", "a", "of", "and", "for", "in", "summer", "spring", "fall", "winter", "role", "position",
          "2026", "2027", "2028", "us", "usa", "university", "early", "career"}


def role_tokens(role: str) -> set[str]:
    words = ("intern" if w in ("internship", "interns") else "engineer" if w == "engineering" else w
             for w in normalize(role).split())
    return {w for w in words if w not in _NOISE}


def same_company(a: str, b: str) -> bool:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return False
    if a.replace(" ", "") == b.replace(" ", ""):
        return True
    short, long = sorted((a, b), key=len)      # "Simbe" vs "Simbe Robotics"
    return len(short) >= 3 and long.startswith(short + " ")


def find_application(company: str, role: str, apps: list[dict]) -> dict | None:
    """The one tracked application this email is about, or None if unclear."""
    same = [a for a in apps if same_company(company, a.get("company", ""))]
    if not role:
        open_apps = [a for a in same if a.get("status") != "Rejected"]
        return open_apps[0] if len(open_apps) == 1 else None
    want, scored = role_tokens(role), []
    for a in same:
        have = role_tokens(a.get("role", ""))
        if want and have:
            scored.append((len(want & have) / len(want | have), a))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored or scored[0][0] < 0.6:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None      # a tie: guessing could mark the wrong application rejected
    return scored[0][1]
