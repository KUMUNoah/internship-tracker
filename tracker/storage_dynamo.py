"""DynamoDB storage for postings. Replaces the local JSON store."""

from __future__ import annotations

import os

import boto3

TABLE_NAME = os.environ.get("TABLE_NAME", "internship-postings")

_table = boto3.resource("dynamodb").Table(TABLE_NAME)

from datetime import datetime, timezone
from botocore.exceptions import ClientError
from .models import Posting

def save_if_new(p: Posting) -> bool:
    """Insert the posting only if its key isn't already in the table.
    Returns True if the posting is new, False if we already had it.
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    item = p.to_dict()
    item["first_seen"] = now
    try:
        _table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(#k)",
            ExpressionAttributeNames={"#k": "key"},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    
    p.first_seen = now
    return True

def save_postings(postings: list[Posting]) -> list[Posting]:
    """Save every posting. Return only the ones that were new."""
    return [p for p in postings if save_if_new(p)]
