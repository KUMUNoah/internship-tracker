"""Daily Lambda: read recent job emails over IMAP (read-only) and update application statuses.

Stores only status, company, role, date and subject line. Never the email body.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import imaplib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr, parsedate_to_datetime

import boto3

from . import applications as store
from .email_rules import classify, extract_role, find_application, resolve_company
from .sources import html_to_text

MAX_BYTES = 200_000     # enough for the text; skips downloading large inline images
_STYLE = re.compile(r"<(style|script|head)\b.*?</\1>", re.I | re.S)


def body_text(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        raw = part.get_content()
    except (LookupError, ValueError):   # unknown charset
        raw = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        raw = html_to_text(_STYLE.sub(" ", raw))
    return raw


def process(msg, apps: list[dict]) -> dict | None:
    """Turn one email into an updated application (and update `apps`), or None if irrelevant."""
    name, sender = parseaddr(str(msg["From"] or ""))
    subject = " ".join(str(msg["Subject"] or "").split())
    body = body_text(msg)
    status = classify(sender, subject, body)
    company = resolve_company(sender, name, subject, body, apps) if status else ""
    if not status or not company:
        return None
    role = extract_role(subject, body)
    try:
        sent = parsedate_to_datetime(str(msg["Date"]))
        sent = sent if sent.tzinfo else sent.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        sent = datetime.now(timezone.utc)
    at = sent.astimezone(timezone.utc).isoformat(timespec="seconds")
    app = find_application(company, role, apps)
    if app is None:
        app_id = store.app_id(company, role)
        app = next((a for a in apps if a["id"] == app_id), None) or {
            "id": app_id, "company": company, "role": role or "(role not stated in email)",
            "needs_review": not role}
    return store.add_event(app, status, at, "email", subject)


def fetch_messages(days: int):
    host = os.environ.get("IMAP_HOST", "imap.gmail.com")
    cred = json.loads(boto3.client("ssm").get_parameter(
        Name=os.environ["MAIL_PARAM"], WithDecryption=True)["Parameter"]["Value"])
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%d-%b-%Y")
    with imaplib.IMAP4_SSL(host, timeout=30) as box:
        box.login(cred["user"], cred["app_password"].replace(" ", ""))
        box.select("INBOX", readonly=True)
        _, data = box.search(None, "SINCE", since)
        for num in data[0].split():
            # PEEK leaves unread mail unread.
            _, parts = box.fetch(num, f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if raw:
                yield email.message_from_bytes(raw, policy=email.policy.default)


def handler(event, context):
    # 3 days of overlap on a daily schedule: a missed run heals itself, markers stop double-counting.
    days = int((event or {}).get("days", 3))
    apps = store.list_applications()
    counts: dict[str, int] = {}
    scanned = failed = 0
    for msg in fetch_messages(days):
        scanned += 1
        try:
            app = process(msg, apps)
        except Exception as e:      # one malformed email shouldn't stop the rest
            failed += 1
            print(f"skipped one email: {type(e).__name__}")
            continue
        if app is None:
            continue
        mid = str(msg["Message-ID"] or f"{msg['Date']}{msg['From']}{msg['Subject']}")
        if store.save(app, marker=hashlib.sha256(mid.encode()).hexdigest()):
            apps[:] = [a for a in apps if a["id"] != app["id"]] + [app]
            latest = app["history"][-1]["status"]
            counts[latest] = counts.get(latest, 0) + 1
    summary = {"scanned": scanned, "updates": counts, "failed": failed}
    print(json.dumps(summary))
    return summary
