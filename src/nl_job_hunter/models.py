from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from selectolax.lexbor import LexborHTMLParser as HTMLParser


class RawJob(BaseModel):
    model_config = ConfigDict(extra="allow")

    source: str
    source_job_id: str | None = None
    url: str
    title: str
    company: str = ""
    location: str = ""
    description: str = ""
    posted_at: datetime | None = None
    salary_text: str = ""
    remote: bool | None = None
    tags: list[str] = Field(default_factory=list)
    company_country: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    def with_defaults(self) -> RawJob:
        self.title = clean_text(self.title)
        self.company = clean_text(self.company)
        self.location = clean_text(self.location)
        self.description = html_to_text(self.description)
        self.salary_text = clean_text(self.salary_text)
        return self


class LanguageDecision(BaseModel):
    dutch_required: bool | None
    confidence: float = 0.0
    reason: str = ""
    dutch_ratio: float = 0.0
    english_ratio: float = 0.0
    is_plus: bool = False
    ambiguous: bool = False
    method: str = "rules"


class LocationDecision(BaseModel):
    allowed: bool
    tier: str = "outside"
    city: str = ""
    score: float = 0
    remote: bool = False
    reason: str = ""


class ScoreResult(BaseModel):
    score: float
    category: str
    reasons: list[str] = Field(default_factory=list)
    components: dict[str, float] = Field(default_factory=dict)


class NormalizedJob(BaseModel):
    model_config = ConfigDict(extra="allow")

    source: str
    source_job_id: str | None = None
    url: str
    title: str
    company: str
    location: str
    description: str
    posted_at: datetime | None = None
    date_posted: date | None = None
    salary_text: str = ""
    remote: bool = False
    tags: list[str] = Field(default_factory=list)
    company_country: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    category: str = ""
    score: float = 0
    reasons: list[str] = Field(default_factory=list)
    components: dict[str, float] = Field(default_factory=dict)
    language_note: str = ""
    location_tier: str = ""
    location_city: str = ""
    fingerprint: str = ""
    date_first_seen: date | None = None


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(str(value))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def html_to_text(value: str | None) -> str:
    if not value:
        return ""
    if "<" not in value and "&" not in value:
        return clean_text(value)
    try:
        tree = HTMLParser(value)
        for node in tree.css("script,style,noscript"):
            node.decompose()
        text = tree.body.text(separator="\n", strip=True) if tree.body else tree.text(
            separator="\n", strip=True
        )
        text = html.unescape(text or "")
    except Exception:
        text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", value, flags=re.I)
        text = clean_text(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        try:
            parsed = datetime.fromtimestamp(timestamp, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        text = str(value).strip()
        if not text:
            return None
        if re.fullmatch(r"\d{10,13}", text):
            return parse_datetime(int(text))
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            try:
                parsed = parsedate_to_datetime(text)
            except (TypeError, ValueError):
                for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
                    try:
                        parsed = datetime.strptime(text, fmt)
                        break
                    except ValueError:
                        parsed = None
                if parsed is None:
                    return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def posting_date(posted_at: datetime | None, fallback: date | None = None) -> date | None:
    if posted_at is not None:
        return posted_at.astimezone(UTC).date()
    return fallback


def stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]
