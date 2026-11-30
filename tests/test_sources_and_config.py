from __future__ import annotations

import json

from nl_job_hunter.sources import ALL_SOURCES
from nl_job_hunter.sources.scrapers import extract_jsonld_jobpostings, jsonld_to_raw


def test_companies_file_has_target_coverage(config) -> None:
    from nl_job_hunter.config import load_companies

    companies = load_companies(config.resolve_path(config.ats.companies_file))
    assert len(companies) >= 100
    names = [str(company["name"]) for company in companies]
    assert len(names) == len(set(names))
    assert any(company.get("ats") == "greenhouse" for company in companies)
    assert any(company.get("ats") == "auto" for company in companies)


def test_all_expected_sources_registered() -> None:
    expected = {
        "arbeitnow",
        "adzuna",
        "jooble",
        "jobbird",
        "iamexpat",
        "ats",
        "indeed",
        "linkedin",
        "glassdoor",
    }
    assert expected <= set(ALL_SOURCES)


def test_standard_jsonld_jobposting() -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": "Data Analyst",
        "description": "<p>SQL and Power BI.</p>",
        "datePosted": "2026-11-28",
        "hiringOrganization": {"@type": "Organization", "name": "Acme"},
        "jobLocation": {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": "Utrecht",
                "addressCountry": "NL",
            },
        },
        "url": "https://example.com/jobs/1",
    }
    html = (
        '<html><head><script type="application/ld+json">'
        + json.dumps(payload)
        + "</script></head><body></body></html>"
    )
    postings = extract_jsonld_jobpostings(html)
    assert len(postings) == 1
    raw = jsonld_to_raw(postings[0], "test", "https://example.com/jobs/1")
    assert raw is not None
    assert raw.title == "Data Analyst"
    assert raw.company == "Acme"
    assert "Utrecht" in raw.location


def test_nextjs_escaped_jsonld_jobposting() -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": "Junior Data Engineer",
        "description": "<p>Python, SQL and Airflow in an English-speaking team.</p>",
        "datePosted": "2026-11-28",
        "hiringOrganization": {"@type": "Organization", "name": "Beta"},
        "jobLocation": {
            "@type": "Place",
            "address": {"addressLocality": "Amsterdam", "addressCountry": "NL"},
        },
        "url": "https://example.com/jobs/2",
    }
    inner = json.dumps(payload)
    html = (
        '<html><body><script>(self.__next_s=self.__next_s||[]).push([0,'
        '{"type":"application/ld+json","children":'
        + json.dumps(inner)
        + "}])</script></body></html>"
    )
    postings = extract_jsonld_jobpostings(html)
    assert len(postings) == 1
    raw = jsonld_to_raw(postings[0], "test", "https://example.com/jobs/2")
    assert raw is not None
    assert raw.title == "Junior Data Engineer"
    assert raw.company == "Beta"
    assert "Amsterdam" in raw.location


def test_html_without_jobposting_returns_empty() -> None:
    assert extract_jsonld_jobpostings("<html><body>No jobs here</body></html>") == []
