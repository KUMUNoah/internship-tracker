import email
import email.policy
import json
import os

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")
from tracker import api_handler, applications, email_handler
from tracker.digest_handler import build_digest
from tracker.ranking import category


def mail(subject, body, name="Acme", date="Wed, 16 Dec 2026 10:00:00 -0800", html=False):
    kind = "html" if html else "plain"
    return email.message_from_string(
        f"From: {name} <no-reply@ashbyhq.com>\nSubject: {subject}\nDate: {date}\nMessage-ID: <1@x>\n"
        f"Content-Type: text/{kind}; charset=utf-8\n\n{body}", policy=email.policy.default)


def test_email_updates_matching_application():
    apps = [{"id": "acme#ml-intern", "company": "Acme", "role": "ML Intern", "status": "Applied", "history": []}]
    out = email_handler.process(mail("Update", "<style>p{}</style><p>Thank you for applying for the ML Intern role. "
                                     "We decided not to move forward.</p>", html=True), apps)
    assert (out["id"], out["status"]) == ("acme#ml-intern", "Rejected")
    assert out["history"][0]["at"] == "2026-12-16T18:00:00+00:00"
    assert "move forward" not in json.dumps(out)      # the body is never stored


def test_unknown_application_is_created():
    out = email_handler.process(mail("Thanks for applying", "We received your application for SWE Intern."), [])
    assert (out["company"], out["role"], out["status"], out["needs_review"]) == ("Acme", "SWE Intern", "Applied", False)
    assert email_handler.process(mail("Lunch?", "Free at noon?"), []) is None


def test_status_only_moves_forward():
    assert applications.next_status("Rejected", "Applied") == "Rejected"
    assert applications.next_status("Applied", "Interview") == "Interview"
    late = applications.add_event({"status": "Interview"}, "Applied", "2026-12-01T00:00:00", "email")
    assert late["status"] == "Interview"
    assert applications.add_event({"status": "Rejected"}, "Applied", "2026-12-01", "dashboard", force=True)["status"] == "Applied"


def test_api_sets_status_and_validates(monkeypatch):
    saved = []
    monkeypatch.setattr(api_handler.store, "list_applications", lambda: [])
    monkeypatch.setattr(api_handler.store, "save", saved.append)
    post = lambda b: api_handler.handler({"routeKey": "POST /applications", "body": json.dumps(b)}, None)
    assert post({"company": "Acme", "role": "ML Intern", "url": "javascript:alert(1)", "status": "Applied"})["statusCode"] == 200
    assert saved[0]["url"] is None
    assert post({"company": "Acme", "role": "x", "status": "Hired"})["statusCode"] == 400
    assert post({"id": "nope", "status": "Applied"})["statusCode"] == 404
    assert post([1])["statusCode"] == 400


def test_category_and_digest():
    assert category("Machine Learning Intern") == "AI/ML"
    assert category("Software Engineer Intern") == "SWE"
    assert category("Plumbing Engineering Intern") == "Other"
    assert category("Retail Intern") == "Other"
    p = {"company": "acme", "title": "ML Intern", "url": "https://x", "category": "AI/ML"}
    subject, text = build_digest([p, p | {"category": "Other", "title": "Plumber"}])
    assert subject.startswith("1 new") and "Plumber" not in text
    assert build_digest([]) is None
