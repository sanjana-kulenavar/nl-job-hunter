from __future__ import annotations

import pytest

from nl_job_hunter.config import FiltersConfig
from nl_job_hunter.filters.quality import excluded_title_reason, is_evergreen_or_fake_posting

FILTERS = FiltersConfig(
    agencies=["Randstad", "Michael Page"],
    exclude_title_terms=["controller", "accountant", "recruiter", "warehouse"],
    evergreen_patterns=["open application", "talent pool", "future opportunities"],
)


@pytest.mark.parametrize(
    "title",
    [
        "Business Controller",
        "Junior Business Controller (Data specialist)",
        "Financial Controller",
        "Accountant",
        "Technical Recruiter",
        "Warehouse Planner",
    ],
)
def test_adjacent_titles_are_excluded(title: str) -> None:
    assert excluded_title_reason(title, FILTERS) is not None


@pytest.mark.parametrize(
    "title",
    [
        "Data Analyst",
        "Junior Data Engineer",
        "Oracle Retail Consultant",
        "Master Data Specialist",
    ],
)
def test_target_titles_are_not_excluded(title: str) -> None:
    assert excluded_title_reason(title, FILTERS) is None


@pytest.mark.parametrize(
    "title",
    ["Open application", "Talent pool", "Future opportunities"],
)
def test_evergreen_titles_rejected(title: str) -> None:
    assert is_evergreen_or_fake_posting(title, "Acme", "Long description", FILTERS)


def test_agency_generic_short_posting_rejected() -> None:
    assert is_evergreen_or_fake_posting(
        "Data Analyst", "Randstad", "Send us your CV.", FILTERS
    )


def test_normal_employer_posting_allowed() -> None:
    assert (
        is_evergreen_or_fake_posting(
            "Data Analyst",
            "Acme",
            "Build SQL reports and dashboards for the finance team. " * 5,
            FILTERS,
        )
        is None
    )
