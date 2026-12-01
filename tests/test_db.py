from __future__ import annotations

from datetime import date

from nl_job_hunter.db import Database
from nl_job_hunter.dedupe import canonicalize_url, make_fingerprint
from nl_job_hunter.models import NormalizedJob


def make_job(company: str, title: str, url: str) -> NormalizedJob:
    return NormalizedJob(
        source="test",
        url=url,
        title=title,
        company=company,
        location="Utrecht",
        description="SQL and reporting in an English-speaking team.",
        date_posted=date(2026, 12, 1),
        score=75,
        category="data_analyst",
        extra={"canonical_url": canonicalize_url(url)},
        fingerprint=make_fingerprint(company, title, "Utrecht"),
    )


def test_same_url_from_different_companies_creates_two_rows(tmp_path) -> None:
    db = Database(tmp_path / "jobs.db")
    first_id, first_created = db.upsert_job(
        make_job("Acme", "Data Analyst", "https://example.com/shared")
    )
    second_id, second_created = db.upsert_job(
        make_job("Other Corp", "Data Analyst", "https://example.com/shared")
    )

    assert first_created is True
    assert second_created is True
    assert first_id != second_id
    assert len(db.list_jobs(status=None, limit=10)) == 2


def test_same_url_same_company_updates_existing_row(tmp_path) -> None:
    db = Database(tmp_path / "jobs.db")
    first_id, first_created = db.upsert_job(
        make_job("Acme", "Data Analyst", "https://example.com/shared")
    )
    second_id, second_created = db.upsert_job(
        make_job("Acme B.V.", "Junior Data Analyst", "https://example.com/shared")
    )

    assert first_created is True
    assert second_created is False
    assert first_id == second_id
    assert len(db.list_jobs(status=None, limit=10)) == 1
