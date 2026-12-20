"""Read postings back out of DynamoDB for the API and the digest (descriptions left out)."""

from __future__ import annotations

from .ranking import category

FIELDS = ("key", "company", "title", "location", "url", "posted_at", "first_seen", "department")


def list_postings(since: str = "") -> list[dict]:
    from .storage_dynamo import _table
    names = {f"#{f}": f for f in FIELDS}        # several are DynamoDB reserved words
    kwargs = {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}
    if since:
        kwargs |= {"FilterExpression": "#first_seen >= :s", "ExpressionAttributeValues": {":s": since}}
    items = []
    while True:
        page = _table.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    for p in items:
        p["category"] = category(p.get("title", ""))
    return sorted(items, key=lambda p: p.get("first_seen", ""), reverse=True)
