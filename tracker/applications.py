"""Applications table: one item per application, plus a short-lived marker per processed email."""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from .email_rules import normalize

TABLE = os.environ.get("APPLICATIONS_TABLE", "internship-applications")
STATUSES = ("Applied", "Assessment", "Interview", "Offer", "Rejected")
_RANK = {"Applied": 0, "Assessment": 1, "Interview": 2, "Offer": 3, "Rejected": 4}
MARKER_DAYS = 90

_table = boto3.resource("dynamodb").Table(TABLE)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def app_id(company: str, role: str) -> str:
    return re.sub(r"\s+", "-", f"{normalize(company)}#{normalize(role) or 'unknown'}")[:500]


def next_status(current: str | None, incoming: str) -> str:
    """Emails only move an application forward: a late 'we got your application' can't undo a rejection."""
    if current not in _RANK:
        return incoming
    return incoming if _RANK[incoming] > _RANK[current] else current


def list_applications() -> list[dict]:
    items, kwargs = [], {"FilterExpression": Attr("kind").eq("application")}
    while True:
        page = _table.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def save(app: dict, marker: str | None = None) -> bool:
    """Write the application. With `marker`, the email is marked processed in the same transaction,
    so an email is applied exactly once even if Lambda retries. False = already processed."""
    app = {k: v for k, v in app.items() if v is not None} | {"kind": "application"}
    if not marker:
        _table.put_item(Item=app)
        return True
    try:
        _table.meta.client.transact_write_items(TransactItems=[
            {"Put": {"TableName": TABLE, "ConditionExpression": "attribute_not_exists(id)",
                     "Item": {"id": f"msg#{marker}", "kind": "marker",
                              "expires_at": int(time.time()) + MARKER_DAYS * 86400}}},
            {"Put": {"TableName": TABLE, "Item": app}}])
        return True
    except ClientError as e:
        reasons = e.response.get("CancellationReasons", [])
        if reasons and reasons[0].get("Code") == "ConditionalCheckFailed":
            return False
        raise


def add_event(app: dict, status: str, at: str, source: str, note: str = "", force: bool = False) -> dict:
    """Return a copy of `app` with the event recorded and the status advanced (or forced, if manual)."""
    out = dict(app)
    out["status"] = status if force else next_status(app.get("status"), status)
    out["history"] = sorted([*app.get("history", []),
                             {"status": status, "at": at, "source": source, "note": note[:200]}],
                            key=lambda h: h["at"])
    out["updated_at"] = max(at, app.get("updated_at", ""))
    if status == "Applied" and not out.get("applied_at"):
        out["applied_at"] = at
    return out
