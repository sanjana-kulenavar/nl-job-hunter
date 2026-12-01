from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from rapidfuzz import fuzz

from .config import DedupeConfig
from .models import NormalizedJob

LEGAL_SUFFIXES = {
    "bv",
    "b.v.",
    "nv",
    "n.v.",
    "vof",
    "inc",
    "inc.",
    "ltd",
    "limited",
    "gmbh",
    "ag",
    "plc",
    "llc",
    "corp",
    "corporation",
    "group",
    "holding",
    "holdings",
    "international",
    "nederland",
    "netherlands",
}

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "source",
    "src",
    "ref",
    "referer",
    "referrer",
    "gh_src",
    "lever-source",
    "lever-origin",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def normalize_company(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    text = text.lower().replace(".", "")
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    words = [word for word in text.split() if word and word not in LEGAL_SUFFIXES]
    return " ".join(words) or text.strip()


def normalize_title(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"\((?:m|f|d|v|x)(?:\s*[/|]\s*(?:m|f|d|v|x))*\)", " ", text)
    text = re.sub(r"\b(?:m|f|d|v|x)\s*/\s*(?:m|f|d|v|x)\b", " ", text)
    text = re.sub(r"\b(?:vacancy|vacature|job|position|functie)\b", " ", text)
    text = re.sub(r"[^a-z0-9+#. ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # "data-analyst" and "data analyst" should match, but "dataanalyst" need not.
    return text


def normalize_location(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"\b(netherlands|nederland|the netherlands)\b", " ", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return url.strip()
    if not parsed.scheme:
        return url.strip()
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
    ]
    path = re.sub(r"/+$", "", parsed.path) or "/"
    hostname = parsed.netloc.lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return urlunparse(
        (parsed.scheme.lower(), hostname, path, "", urlencode(query), "")
    )


def make_fingerprint(company: str, title: str, location: str) -> str:
    key = "|".join(
        [
            normalize_company(company),
            normalize_title(title),
            normalize_location(location),
        ]
    )
    return hashlib.sha1(key.encode("utf-8")).hexdigest()


def _value(job: NormalizedJob | dict, key: str) -> str:
    if isinstance(job, dict):
        return str(job.get(key) or "")
    return str(getattr(job, key, "") or "")


def _canonical(job: NormalizedJob | dict) -> str:
    if isinstance(job, NormalizedJob):
        return str(job.extra.get("canonical_url") or canonicalize_url(job.url))
    return str(job.get("canonical_url") or canonicalize_url(str(job.get("url") or "")))


@dataclass
class DuplicateMatch:
    duplicate: NormalizedJob | dict
    reasons: list[str] = field(default_factory=list)


def is_duplicate(
    a: NormalizedJob | dict,
    b: NormalizedJob | dict,
    config: DedupeConfig | None = None,
) -> bool:
    config = config or DedupeConfig()
    company_a = normalize_company(_value(a, "company"))
    company_b = normalize_company(_value(b, "company"))

    # A shared posting URL normally means the same vacancy, but the same role
    # advertised by two different companies is a distinct opportunity. The
    # user explicitly wants different-company versions kept.
    if _canonical(a) and _canonical(a) == _canonical(b):
        if not company_a or not company_b:
            return True
        if fuzz.token_set_ratio(company_a, company_b) >= config.fuzzy_company_threshold:
            return True

    if _value(a, "fingerprint") and _value(a, "fingerprint") == _value(b, "fingerprint"):
        return True

    title_a = normalize_title(_value(a, "title"))
    title_b = normalize_title(_value(b, "title"))
    location_a = normalize_location(_value(a, "location"))
    location_b = normalize_location(_value(b, "location"))
    if not company_a or not company_b or not title_a or not title_b:
        return False
    if location_a and location_b and location_a != location_b:
        # Same role can be posted for "Utrecht" and "Utrecht, Netherlands"; that
        # was already normalized. Different cities are distinct jobs.
        return False
    company_similar = fuzz.token_set_ratio(company_a, company_b) >= config.fuzzy_company_threshold
    title_similar = fuzz.token_set_ratio(title_a, title_b) >= config.fuzzy_title_threshold
    return company_similar and title_similar


def deduplicate(
    jobs: list[NormalizedJob], config: DedupeConfig | None = None
) -> tuple[list[NormalizedJob], list[tuple[int, NormalizedJob]]]:
    """Keep highest-scoring job per fuzzy duplicate cluster.

    Returns (unique_jobs, [(index_of_unique, dropped_job)]).
    """
    config = config or DedupeConfig()
    ordered = sorted(jobs, key=lambda job: job.score, reverse=True)
    unique: list[NormalizedJob] = []
    dropped: list[tuple[int, NormalizedJob]] = []
    for job in ordered:
        match_index = next(
            (index for index, kept in enumerate(unique) if is_duplicate(job, kept, config)),
            None,
        )
        if match_index is None:
            unique.append(job)
            continue
        kept = unique[match_index]
        if job.source not in kept.extra.setdefault("sources", []):
            kept.extra.setdefault("sources", []).append(job.source)
        # Preserve the best application URL, usually the employer's ATS URL.
        if len(job.description) > len(kept.description):
            kept.description = job.description
        dropped.append((match_index, job))
    return unique, dropped
