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
