from __future__ import annotations

from datetime import date

from nl_job_hunter.report import generate_report


def sample_jobs() -> list[dict]:
    return [
        {
            "title": "Oracle Retail Consultant",
            "company": "Acme | Retail",
            "location": "Utrecht",
            "url": "https://example.com/oracle",
            "score": 91.5,
            "category": "oracle",
            "reasons": ["Role match: PL/SQL & Oracle Retail", "Primary location"],
            "date_posted": "2026-11-29",
        },
        {
            "title": "Data Analyst",
            "company": "Beta",
            "location": "Rotterdam",
            "url": "https://example.com/analyst",
            "score": 63.0,
            "category": "data_analyst",
            "reasons": ["Role match: Data / BI Analysis"],
            "date_posted": "2026-11-28",
        },
        {
            "title": "Too low",
            "company": "Gamma",
            "location": "Amsterdam",
            "url": "https://example.com/low",
            "score": 5.0,
            "category": "data_analyst",
            "reasons": [],
            "date_posted": "2026-11-28",
        },
    ]


def test_report_groups_by_category_and_filters_low_scores(config, tmp_path) -> None:
    cfg = config.model_copy(deep=True)
    cfg.root_dir = tmp_path
    cfg.report.min_score = 20
    cfg.report.top_n = 30

    paths = generate_report(
        sample_jobs(),
        cfg,
        {"sources": {"test": {"status": "ok", "fetched": 3}}, "new": 3},
        date(2026, 11, 30),
    )

    markdown = paths["markdown"].read_text(encoding="utf-8")
    html = paths["html"].read_text(encoding="utf-8")

    assert "PL/SQL & Oracle Retail" in markdown
    assert "Data / BI Analysis" in markdown
    assert "Oracle Retail Consultant" in markdown
    assert "Too low" not in markdown
    assert "Acme \\| Retail" in markdown
    assert "https://example.com/oracle" in html
    assert "<title>" in html
    assert paths["markdown"].name == "2026-11-30.md"


def test_report_limits_to_top_n(config, tmp_path) -> None:
    cfg = config.model_copy(deep=True)
    cfg.root_dir = tmp_path
    cfg.report.min_score = 0
    cfg.report.top_n = 1

    paths = generate_report(
        sample_jobs(),
        cfg,
        {"sources": {}, "new": 3},
        date(2026, 11, 30),
    )
    markdown = paths["markdown"].read_text(encoding="utf-8")
    assert "Oracle Retail Consultant" in markdown
    assert "Data Analyst" not in markdown


def test_empty_report_has_helpful_message(config, tmp_path) -> None:
    cfg = config.model_copy(deep=True)
    cfg.root_dir = tmp_path
    paths = generate_report(
        [], cfg, {"sources": {}, "new": 0}, date(2026, 11, 30)
    )
    markdown = paths["markdown"].read_text(encoding="utf-8")
    assert "No new matching jobs today" in markdown
