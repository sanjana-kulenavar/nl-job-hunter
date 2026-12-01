from __future__ import annotations

from typing import Any

import pytest

from nl_job_hunter.dedupe import make_fingerprint
from nl_job_hunter.sheets import (
    SHEET_HEADERS,
    SheetSyncError,
    job_key,
    row_for_job,
    sync_jobs_to_worksheet,
)


class FakeWorksheet:
    title = "Jobs"

    def __init__(self, values: list[list[Any]] | None = None) -> None:
        self.data = [list(row) for row in (values or [])]

    def get_all_values(self) -> list[list[str]]:
        return [[str(cell) for cell in row] for row in self.data]

    def append_row(self, row: list[Any], **_: Any) -> None:
        self.data.append(list(row))

    def append_rows(self, rows: list[list[Any]], **_: Any) -> None:
        self.data.extend(list(row) for row in rows)


def job(
    *,
    company: str = "Acme",
    title: str = "Data Analyst",
    location: str = "Utrecht",
    url: str = "https://example.com/jobs/1",
    score: float = 80.0,
    job_id: int = 1,
    category: str = "data_analyst",
) -> dict[str, Any]:
    return {
        "id": job_id,
        "fingerprint": make_fingerprint(company, title, location),
        "status": "new",
        "score": score,
        "title": title,
        "company": company,
        "location": location,
        "date_posted": "2026-11-30",
        "date_first_seen": "2026-12-01",
        "category": category,
        "source": "test",
        "sources": ["test"],
        "salary": "",
        "reasons": ["Role match", "Primary location"],
        "language_note": "English posting",
        "url": url,
    }


def test_initial_sync_creates_headers_and_rows() -> None:
    sheet = FakeWorksheet()
    result = sync_jobs_to_worksheet(sheet, [job()])
    assert result["appended"] == 1
    assert sheet.data[0] == SHEET_HEADERS
    assert sheet.data[1][SHEET_HEADERS.index("Title")] == "Data Analyst"


def test_second_sync_does_not_repeat_the_same_job() -> None:
    sheet = FakeWorksheet()
    sync_jobs_to_worksheet(sheet, [job()])
    result = sync_jobs_to_worksheet(sheet, [job()])
    assert result["appended"] == 0
    assert result["already_present"] == 1
    assert len(sheet.data) == 2


def test_same_title_at_different_company_is_appended() -> None:
    first = job(company="Acme")
    second = job(company="Other Corp", url="https://example.com/jobs/2", job_id=2)
    assert job_key(first) != job_key(second)

    sheet = FakeWorksheet()
    result = sync_jobs_to_worksheet(sheet, [first, second])
    assert result["appended"] == 2
    companies = {row[SHEET_HEADERS.index("Company")] for row in sheet.data[1:]}
    assert companies == {"Acme", "Other Corp"}


def test_same_url_at_different_company_is_appended() -> None:
    first = job(company="Acme", url="https://example.com/shared")
    second = job(company="Other Corp", url="https://example.com/shared", job_id=2)
    sheet = FakeWorksheet()
    result = sync_jobs_to_worksheet(sheet, [first, second])
    assert result["appended"] == 2


def test_user_added_column_and_existing_rows_are_preserved() -> None:
    headers = [*SHEET_HEADERS, "My Notes"]
    existing = row_for_job(job(), headers)
    existing[headers.index("My Notes")] = "keep this"
    sheet = FakeWorksheet([headers, existing])

    result = sync_jobs_to_worksheet(
        sheet,
        [job(), job(company="Other Corp", url="https://example.com/2", job_id=2)],
    )
    assert result["appended"] == 1
    assert sheet.data[1][headers.index("My Notes")] == "keep this"
    assert sheet.data[2][headers.index("My Notes")] == ""


def test_reordered_columns_are_mapped_by_header_name() -> None:
    headers = list(SHEET_HEADERS)
    title_index = headers.index("Title")
    company_index = headers.index("Company")
    headers[title_index], headers[company_index] = (
        headers[company_index],
        headers[title_index],
    )
    sheet = FakeWorksheet([headers])
    sync_jobs_to_worksheet(sheet, [job()])
    row = [str(cell) for cell in sheet.data[1]]
    assert row[headers.index("Title")] == "Data Analyst"
    assert row[headers.index("Company")] == "Acme"


def test_missing_job_key_column_raises_clear_error() -> None:
    headers = [header for header in SHEET_HEADERS if header != "Job Key"]
    sheet = FakeWorksheet([headers])
    with pytest.raises(SheetSyncError, match="Job Key"):
        sync_jobs_to_worksheet(sheet, [job()])


def test_formula_like_title_is_not_executed() -> None:
    sheet = FakeWorksheet()
    sync_jobs_to_worksheet(sheet, [job(title="=HYPERLINK(\"https://evil\")")])
    title = sheet.data[1][SHEET_HEADERS.index("Title")]
    assert title.startswith("'=")


def test_category_label_used_in_sheet() -> None:
    sheet = FakeWorksheet()
    sync_jobs_to_worksheet(
        sheet,
        [job(category="data_analyst")],
        category_labels={"data_analyst": "Data / BI Analysis"},
    )
    category = sheet.data[1][SHEET_HEADERS.index("Category")]
    assert category == "Data / BI Analysis"
