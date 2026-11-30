from __future__ import annotations

import pytest

from nl_job_hunter.config import SeniorityConfig
from nl_job_hunter.filters.seniority import evaluate_seniority, extract_years_required

CONFIG = SeniorityConfig(
    reject_title_terms=[
        "senior",
        "sr.",
        "sr",
        "lead",
        "principal",
        "head",
        "manager",
        "architect",
        "director",
        "staff",
        "vp",
        "chief",
    ],
    max_years=4,
)


@pytest.mark.parametrize(
    "title",
    [
        "Senior Data Analyst",
        "Sr. Data Engineer",
        "Sr Data Engineer",
        "Lead Data Analyst",
        "Principal Data Engineer",
        "Head of Analytics",
        "Data Manager",
        "Data Architect",
        "Director of Data",
        "Staff Data Engineer",
        "VP Analytics",
        "Chief Data Officer",
        "Engineering Manager",
        "Team Lead",
    ],
)
def test_rejects_senior_titles(title: str) -> None:
    decision = evaluate_seniority(title, "A normal description.", CONFIG)
    assert decision.allowed is False, decision.reason


@pytest.mark.parametrize(
    "title",
    [
        "Junior Data Analyst",
        "Data Analyst",
        "Medior Data Engineer",
        "Graduate Data Analyst",
        "Data Engineering Trainee",
        "Business Intelligence Analyst",
        "Junior Business Analyst",
        "Data Management Analyst",
        "Staffing Coordinator",
    ],
)
def test_accepts_junior_to_mid_titles(title: str) -> None:
    decision = evaluate_seniority(title, "A normal description.", CONFIG)
    assert decision.allowed is True, decision.reason


def test_rejects_five_plus_years() -> None:
    decision = evaluate_seniority(
        "Data Analyst", "You have at least 5 years of experience with SQL.", CONFIG
    )
    assert decision.allowed is False
    assert decision.years_required == 5


def test_accepts_three_years() -> None:
    decision = evaluate_seniority(
        "Data Analyst", "You have 3 years of experience with SQL and reporting.", CONFIG
    )
    assert decision.allowed is True


def test_rejects_dutch_years_requirement() -> None:
    decision = evaluate_seniority(
        "Data analist", "Minimaal 6 jaar werkervaring met SQL is vereist.", CONFIG
    )
    assert decision.allowed is False


def test_extracts_range_minimum() -> None:
    assert extract_years_required("You need 3-5 years of experience in data.") == 3


def test_junior_title_scores_highest() -> None:
    assert evaluate_seniority("Junior Data Analyst", "", CONFIG).score == 100
    assert evaluate_seniority("Data Analyst", "", CONFIG).score == 65
