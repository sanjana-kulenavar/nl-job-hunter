from __future__ import annotations

from datetime import date

from nl_job_hunter.config import DedupeConfig
from nl_job_hunter.dedupe import (
    canonicalize_url,
    deduplicate,
    is_duplicate,
    make_fingerprint,
    normalize_company,
    normalize_title,
)
from nl_job_hunter.models import NormalizedJob

CONFIG = DedupeConfig(fuzzy_company_threshold=90, fuzzy_title_threshold=90)


def job(
    company: str = "Acme B.V.",
    title: str = "Data Analyst",
    location: str = "Utrecht",
    source: str = "test",
    score: float = 70,
    url: str = "https://example.com/job/1",
) -> NormalizedJob:
    return NormalizedJob(
        source=source,
        url=url,
        title=title,
        company=company,
        location=location,
        description="English description with SQL and Power BI.",
        date_posted=date(2026, 1, 1),
        score=score,
        category="data_analyst",
        extra={"canonical_url": canonicalize_url(url)},
    )


def test_normalizes_company_suffixes() -> None:
    assert normalize_company("Acme B.V.") == normalize_company("Acme")
    assert normalize_company("Bol.com B.V.") == normalize_company("bolcom")


def test_normalizes_gender_markers_and_punctuation() -> None:
    assert normalize_title("Junior Data Analyst (m/f/d)") == "junior data analyst"
    assert normalize_title("Data-Analyst") == "data analyst"


def test_exact_fingerprint_match() -> None:
    assert make_fingerprint("Acme B.V.", "Data Analyst", "Utrecht, Netherlands") == make_fingerprint(
        "Acme", "Data Analyst", "Utrecht"
    )


def test_duplicate_across_sources() -> None:
    first = job(source="adzuna")
    second = job(source="jobbird", title="Data Analyst (m/f/d)")
    assert is_duplicate(first, second, CONFIG)


def test_not_duplicate_when_city_differs() -> None:
    first = job(location="Utrecht")
    second = job(location="Rotterdam", url="https://example.com/job/2")
    assert not is_duplicate(first, second, CONFIG)


def test_not_duplicate_when_company_differs() -> None:
    first = job(company="Acme")
    second = job(company="Other Corp", url="https://example.com/job/3")
    assert not is_duplicate(first, second, CONFIG)


def test_same_url_from_different_company_is_kept() -> None:
    first = job(company="Acme", url="https://example.com/shared-posting")
    second = job(company="Other Corp", url="https://example.com/shared-posting")
    assert not is_duplicate(first, second, CONFIG)


def test_same_url_same_company_is_duplicate() -> None:
    first = job(company="Acme", url="https://example.com/shared-posting")
    second = job(
        company="Acme B.V.",
        title="Data Analyst (m/f/d)",
        url="https://example.com/shared-posting",
    )
    assert is_duplicate(first, second, CONFIG)


def test_fuzzy_title_match() -> None:
    first = job(title="Junior Data Analyst")
    second = job(title="Junior Data Analyst - Reporting")
    assert is_duplicate(first, second, CONFIG)


def test_canonical_url_strips_tracking() -> None:
    assert canonicalize_url(
        "https://www.example.com/jobs/1?utm_source=linkedin&gh_src=abc#apply"
    ) == "https://example.com/jobs/1"


def test_deduplicate_keeps_highest_score_and_merges_sources() -> None:
    low = job(source="adzuna", score=60, url="https://example.com/jobs/1?utm_source=x")
    high = job(source="jobbird", score=85, url="https://example.com/jobs/1")
    unique, dropped = deduplicate([low, high], CONFIG)
    assert len(unique) == 1
    assert len(dropped) == 1
    assert unique[0].score == 85
    assert "adzuna" in unique[0].extra["sources"]


def test_deduplicate_keeps_distinct_roles() -> None:
    first = job(title="Data Analyst")
    second = job(title="Data Engineer", url="https://example.com/job/2")
    unique, dropped = deduplicate([first, second], CONFIG)
    assert len(unique) == 2
    assert dropped == []
