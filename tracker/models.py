"""The one shape every job board's data gets normalized into."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Posting:
    source: str          # "greenhouse" | "lever" | "ashby"
    company: str         # board token, e.g. "stripe"
    job_id: str          # the board's own id for the posting
    title: str
    location: str
    url: str
    department: str = ""
    posted_at: str = ""  # ISO-8601 when the board provides it
    description: str = ""  # plain text; used for embeddings in step 3
    first_seen: str = ""   # set by storage the first time we see it
    extra: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        """Globally unique id. This becomes the DynamoDB partition key later."""
        return f"{self.source}:{self.company}:{self.job_id}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Posting":
        d = {k: v for k, v in d.items() if k != "key"}
        return cls(**d)
