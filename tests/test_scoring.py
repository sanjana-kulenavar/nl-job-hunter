from __future__ import annotations

from datetime import date

import pytest

from nl_job_hunter.dedupe import canonicalize_url
from nl_job_hunter.models import NormalizedJob
from nl_job_hunter.scoring import (
    detect_category,
    parse_annual_salary,
    score_job,
)

TODAY = date(2026, 11, 30)


def make_job(
    title: str,
    description: str,
    *,
    location: str = "Utrecht, Netherlands",
    company: str = "Acme",
    salary: str = "",
    posted: date = TODAY,
    remote: bool = False,
) -> NormalizedJob:
    return NormalizedJob(
        source="test",
        url="https://example.com/job",
        title=title,
        company=company,
        location=location,
        description=description,
        salary_text=salary,
        date_posted=posted,
        remote=remote,
        extra={"canonical_url": canonicalize_url("https://example.com/job")},
    )


def test_oracle_role_detected_from_title(config) -> None:
    category, role = detect_category("Oracle Retail RMS Consultant", "", config)
    assert category == "oracle"
    assert role is not None and role.priority == 100


def test_oracle_role_detected_from_description(config) -> None:
    category, _ = detect_category(
        "Technical Consultant", "Experience with Oracle Retail Merchandising and PL/SQL.", config
    )
    assert category == "oracle"


def test_traineeship_beats_discipline_category(config) -> None:
    category, _ = detect_category("Data Engineering Traineeship", "Graduate programme.", config)
    assert category == "traineeship"


@pytest.mark.parametrize(
    "title",
    [
        "Data Engineering Traineeship",
        "Graduate Programme Data Analytics",
        "IT Traineeship",
        "Business Intelligence Internship",
    ],
)
def test_data_it_traineeships_accepted(config, title: str) -> None:
    category, _ = detect_category(title, "A graduate programme.", config)
    assert category == "traineeship"


@pytest.mark.parametrize(
    "title,description",
    [
        ("Vintage Fashion Operations Internship", "Upload items and support the shop."),
        (
            "Internship - 3D Vision for Robotics",
            "Build software for computer vision and perception on UAVs.",
        ),
        ("Marketing Internship", "Support campaigns and social media."),
        ("Talent & Recruitment Internship", "Source candidates and schedule interviews."),
    ],
)
def test_non_data_internships_rejected(config, title: str, description: str) -> None:
    category, _ = detect_category(title, description, config)
    assert category is None


def test_graduate_programme_with_data_description_accepted(config) -> None:
    category, _ = detect_category(
        "Graduate Programme",
        "You will rotate through data analytics, SQL reporting and business intelligence teams.",
        config,
    )
    assert category == "traineeship"


def test_unknown_role_returns_none(config) -> None:
    category, _ = detect_category("Field Service Engineer", "Repair equipment.", config)
    assert category is None


def test_oracle_outranks_data_analyst(config) -> None:
    oracle = make_job(
        "PL/SQL Developer",
        "Oracle Retail RMS, PL/SQL, SQL, ETL and data analysis. English-speaking team.",
    )
    analyst = make_job(
        "Data Analyst",
        "SQL, Power BI, Excel, data analysis and reporting. English-speaking team.",
    )
    oracle_score = score_job(oracle, config, today=TODAY)
    analyst_score = score_job(analyst, config, today=TODAY)
    assert oracle_score.category == "oracle"
    assert analyst_score.category == "data_analyst"
    assert oracle_score.score > analyst_score.score


def test_primary_location_scores_higher_than_lower(config) -> None:
    description = "SQL, Power BI, Excel and data analysis."
    utrecht = score_job(make_job("Data Analyst", description), config, today=TODAY)
    rotterdam = score_job(
        make_job("Data Analyst", description, location="Rotterdam, Netherlands"),
        config,
        today=TODAY,
    )
    assert utrecht.score > rotterdam.score


def test_english_environment_bonus(config) -> None:
    base = score_job(
        make_job("Data Analyst", "SQL, Power BI and data analysis."), config, today=TODAY
    )
    bonus = score_job(
        make_job(
            "Data Analyst",
            "SQL, Power BI and data analysis. We have an international team and an "
            "English-speaking environment.",
        ),
        config,
        today=TODAY,
    )
    assert bonus.score > base.score


def test_freshness_affects_score(config) -> None:
    fresh = score_job(
        make_job("Data Analyst", "SQL and data analysis.", posted=TODAY), config, today=TODAY
    )
    old = score_job(
        make_job("Data Analyst", "SQL and data analysis.", posted=date(2026, 11, 27)),
        config,
        today=TODAY,
    )
    assert fresh.score > old.score


def test_dutch_plus_penalty(config) -> None:
    job = make_job("Data Analyst", "SQL, Power BI and data analysis.")
    normal = score_job(job, config, today=TODAY)
    plus = score_job(job, config, today=TODAY, language_is_plus=True)
    assert plus.score < normal.score


def test_sponsorship_bonus_when_enabled(config) -> None:
    job = make_job(
        "Data Analyst", "SQL and data analysis.", company="Booking.com", location="Amsterdam"
    )
    baseline = score_job(job, config, today=TODAY)
    sponsored = config.model_copy(deep=True)
    sponsored.profile.needs_sponsorship = True
    boosted = score_job(job, sponsored, today=TODAY)
    assert boosted.score > baseline.score
    assert any("IND sponsor" in reason for reason in boosted.reasons)


def test_parse_monthly_salary() -> None:
    assert parse_annual_salary("€ 3.500 - € 4.500 per month") == 54000


def test_parse_yearly_salary() -> None:
    assert parse_annual_salary("EUR 50,000 per year") == 50000


def test_parse_salary_range() -> None:
    assert parse_annual_salary("Salary: €45.000 - €55.000") == 55000


def test_salary_not_listed_neutral(config) -> None:
    result = score_job(
        make_job("Data Analyst", "SQL and data analysis."), config, today=TODAY
    )
    assert result.components["salary"] == 50
