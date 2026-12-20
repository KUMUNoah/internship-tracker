"""Dashboard API. API Gateway has already verified the Cognito token before this runs.

GET  /postings       every stored internship
GET  /applications   every tracked application
POST /applications   {id} or {company, role, url, posting_key} plus {status}: set a status by hand
"""

from __future__ import annotations

import json
import time
from decimal import Decimal

from . import applications as store
from .postings_view import list_postings

_cache = {"at": 0.0, "postings": []}     # survives between requests on a warm container
CACHE_S = 300


def _reply(code: int, body) -> dict:
    return {"statusCode": code, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(body, default=lambda o: int(o) if isinstance(o, Decimal) else str(o))}


def set_status(body: dict) -> dict:
    status = body.get("status")
    if status not in store.STATUSES:
        return _reply(400, {"error": f"status must be one of {', '.join(store.STATUSES)}"})
    apps = {a["id"]: a for a in store.list_applications()}
    if body.get("id"):
        app = apps.get(body["id"])
        if not app:
            return _reply(404, {"error": "No such application"})
    else:
        company, role = str(body.get("company") or "")[:200], str(body.get("role") or "")[:300]
        url = str(body.get("url") or "")[:1000]
        if not company or not role:
            return _reply(400, {"error": "company and role are required"})
        new_id = store.app_id(company, role)
        app = apps.get(new_id) or {
            "id": new_id, "company": company, "role": role,
            "url": url if url.startswith("https://") else None, "posting_key": body.get("posting_key")}
    app = store.add_event(app, status, store.now_iso(), "dashboard", force=True)
    app["needs_review"] = False
    store.save(app)
    return _reply(200, app)


def handler(event, context):
    route = event.get("routeKey")
    if route == "GET /postings":
        if time.time() - _cache["at"] > CACHE_S:
            _cache.update(postings=list_postings(), at=time.time())
        return _reply(200, _cache["postings"])
    if route == "GET /applications":
        return _reply(200, store.list_applications())
    if route == "POST /applications":
        try:
            body = json.loads(event.get("body") or "")
        except ValueError:
            body = None
        return set_status(body) if isinstance(body, dict) else _reply(400, {"error": "Body must be a JSON object"})
    return _reply(404, {"error": "Not found"})
