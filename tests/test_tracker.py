from tracker.filters import is_internship, matches_location
from tracker.models import Posting
from tracker.sources import html_to_text, parse_ashby, parse_greenhouse, parse_lever
from tracker import storage


def P(title, location="", **extra):
    return Posting("greenhouse", "acme", title, title, location, "https://x", extra=extra)


# ------------------------------------------------------------------ filters

def test_intern_titles_match():
    for t in ["Software Engineer Intern", "Internship - ML", "Summer 2027 Interns",
              "Co-op, Data Science", "Coop Engineer"]:
        assert is_internship(P(t)), t


def test_non_intern_titles_rejected():
    for t in ["Internal Tools Engineer", "International Tax Manager", "Software Engineer"]:
        assert not is_internship(P(t)), t


def test_phd_excluded_by_default():
    assert not is_internship(P("PhD Research Intern"))
    assert is_internship(P("PhD Research Intern"), include_phd=True)


def test_phd_listed_with_bachelors_kept():
    assert is_internship(P("2027 Summer Intern, BS/MS/PhD, Software Engineer, Eval Data Infra"))
    assert is_internship(P("Research Intern (Bachelor's, Master's or PhD)"))
    assert not is_internship(P("2027 Summer Intern, PhD, Data Science"))
    assert not is_internship(P("2027 Summer Intern, MS/PhD, Semantics"))


def test_student_worker_counts():
    assert is_internship(P("Contract Student Worker - Software Engineer (20/hrs week)"))
    assert is_internship(P("Student Workers, Data"))


def test_mba_and_legal_always_excluded():
    assert not is_internship(P("Investment Analyst MBA Intern"), include_phd=True)
    assert not is_internship(P("Legal Intern, Privacy"))


def test_commitment_field_counts():
    assert is_internship(P("Software Engineer", commitment="Intern"))


def test_location_california_and_remote():
    assert matches_location(P("x", "San Francisco, CA"), ["california"])
    assert matches_location(P("x", "Irvine, California"), ["california"])
    assert matches_location(P("x", "Remote - US"), ["california"])
    assert not matches_location(P("x", "New York, NY"), ["california"])
    assert matches_location(P("x", "New York, NY"), [])


# ------------------------------------------------------------------ parsers

def test_html_to_text_double_escaped():
    assert html_to_text("&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;") == "Hello & welcome"


def test_parse_greenhouse():
    data = {"jobs": [{"id": 1, "title": " SWE Intern ", "location": {"name": "SF"},
                      "absolute_url": "u", "departments": [{"name": "Eng"}],
                      "first_published": "2026-11-01", "content": "&lt;b&gt;hi&lt;/b&gt;"}]}
    [p] = parse_greenhouse("stripe", data)
    assert (p.key, p.title, p.location, p.department, p.description) == \
        ("greenhouse:stripe:1", "SWE Intern", "SF", "Eng", "hi")


def test_parse_lever():
    data = [{"id": "a", "text": "ML Intern", "hostedUrl": "u", "createdAt": 0,
             "categories": {"allLocations": ["NYC", "SF"], "team": "AI", "commitment": "Intern"}}]
    [p] = parse_lever("palantir", data)
    assert p.location == "NYC; SF" and p.extra["commitment"] == "Intern" and p.posted_at == ""


def test_parse_ashby_skips_unlisted():
    data = {"jobs": [
        {"id": "1", "title": "Intern", "location": "SF", "secondaryLocations": [{"location": "NYC"}],
         "jobUrl": "u", "isListed": True},
        {"id": "2", "title": "Hidden", "isListed": False},
    ]}
    [p] = parse_ashby("openai", data)
    assert p.location == "SF; NYC"


# ------------------------------------------------------------------ storage

def test_merge_tracks_new_and_keeps_first_seen(tmp_path):
    a, b = P("A Intern"), P("B Intern")
    store, new = storage.merge({}, [a])
    assert new == [a]
    first = a.first_seen

    store, new = storage.merge(store, [P("A Intern"), b])
    assert [p.title for p in new] == ["B Intern"]
    assert store[a.key].first_seen == first

    path = tmp_path / "db.json"
    storage.save(path, store)
    assert storage.load(path).keys() == store.keys()


# ---------------------------------------------------------------- discovery

from tracker.discovery import board_from_url, boards_from_listings, merge_boards


def test_board_from_url_formats():
    assert board_from_url("https://job-boards.greenhouse.io/stripe/jobs/123") == ("greenhouse", "stripe")
    assert board_from_url("https://boards.greenhouse.io/airbnb/jobs/9") == ("greenhouse", "airbnb")
    assert board_from_url(
        "https://boards.greenhouse.io/embed/job_app?for=gemini&token=7875125") == ("greenhouse", "gemini")
    assert board_from_url("https://jobs.lever.co/CesiumAstro/abc/apply") == ("lever", "CesiumAstro")
    assert board_from_url("https://jobs.ashbyhq.com/openai/def/application?embed=true") == ("ashby", "openai")


def test_board_from_url_rejects_unusable():
    assert board_from_url("https://boards.greenhouse.io/embed/job_app?token=7713841003") is None
    assert board_from_url("https://job-boards.eu.greenhouse.io/acme/jobs/1") is None  # EU API differs
    assert board_from_url("https://nvidia.wd5.myworkdayjobs.com/x") is None
    assert board_from_url("not a url") is None


def test_boards_deduped_case_insensitively():
    listings = [{"url": "https://jobs.ashbyhq.com/Etched/1"}, {"url": "https://jobs.ashbyhq.com/etched/2"},
                {"url": "https://jobs.lever.co/tri/3"}, {}]
    assert boards_from_listings(listings) == [("ashby", "Etched"), ("lever", "tri")]
    assert merge_boards([("lever", "tri")], [("lever", "TRI"), ("ashby", "x")]) == [
        ("lever", "tri"), ("ashby", "x")]


# ---------------------------------------------------------------- retries

import io
import urllib.error

from tracker import sources


def test_get_json_retries_429_then_succeeds(monkeypatch):
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def fake_urlopen(req, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "0"}, None)
        return Resp(b'{"ok": true}')

    monkeypatch.setattr(sources.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert sources._get_json("https://boards-api.greenhouse.io/v1/boards/x/jobs") == {"ok": True}
    assert len(calls) == 3


def test_get_json_does_not_retry_404(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(sources.urllib.request, "urlopen", fake_urlopen)
    try:
        sources._get_json("https://api.lever.co/v0/postings/x")
        assert False, "should raise"
    except urllib.error.HTTPError as e:
        assert e.code == 404
    assert len(calls) == 1


def test_canada_is_not_california():
    for loc in ["Toronto, Canada", "Toronto, ON, CA", "Remote - Ireland", "Remote, Canada"]:
        assert not matches_location(P("x", loc), ["california"]), loc
    for loc in ["San Francisco, CA; Toronto, Canada", "Fremont, CA", "CA, USA", "Remote", "Remote - US"]:
        assert matches_location(P("x", loc), ["california"]), loc
