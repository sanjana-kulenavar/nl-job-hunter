from __future__ import annotations

import json
import logging
import os
from typing import Any

import gspread
from google.oauth2.service_account import Credentials

from .config import AppConfig, SpreadsheetConfig
from .dedupe import make_fingerprint

logger = logging.getLogger("nl_job_hunter.sheets")

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# Order matters only when creating a brand-new sheet. On later runs every
# value is placed by header name, so the user can reorder or insert columns.
SHEET_HEADERS = [
    "Status",
    "Score",
    "Title",
    "Company",
    "Location",
    "Date Posted",
    "Added Date",
    "Category",
    "Source",
    "Sources",
    "Salary",
    "Match Reasons",
    "Language Note",
    "Apply URL",
    "Job ID",
    "Job Key",
]

REQUIRED_HEADERS = ("Job Key",)


class SheetSyncError(RuntimeError):
    """A sheet could not be prepared or written safely."""


def job_key(job: dict[str, Any]) -> str:
    """Stable identity that treats different companies as different jobs."""
    fingerprint = str(job.get("fingerprint") or "").strip()
    if fingerprint:
        return fingerprint
    return make_fingerprint(
        str(job.get("company") or ""),
        str(job.get("title") or ""),
        str(job.get("location") or ""),
    )


def _cell(value: Any) -> Any:
    if isinstance(value, (int, float)):
        return value
    text = str(value or "")
    # Prevent a title/company beginning with =, +, - or @ from being executed
    # as a spreadsheet formula. Numbers remain real numbers.
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _category_label(job: dict[str, Any], labels: dict[str, str]) -> str:
    key = str(job.get("category") or "")
    return labels.get(key, key.replace("_", " ").title())


def row_for_job(
    job: dict[str, Any],
    headers: list[str],
    category_labels: dict[str, str] | None = None,
) -> list[Any]:
    labels = category_labels or {}
    sources = job.get("sources") or []
    if not isinstance(sources, list):
        sources = [str(sources)]
    reasons = job.get("reasons") or []
    if not isinstance(reasons, list):
        reasons = [str(reasons)]
    values = {
        "Status": job.get("status") or "new",
        "Score": round(float(job.get("score") or 0), 1),
        "Title": job.get("title") or "",
        "Company": job.get("company") or "",
        "Location": job.get("location") or "",
        "Date Posted": job.get("date_posted") or "",
        "Added Date": job.get("date_first_seen") or "",
        "Category": _category_label(job, labels),
        "Source": job.get("source") or "",
        "Sources": ", ".join(str(source) for source in sources),
        "Salary": job.get("salary") or "",
        "Match Reasons": " | ".join(str(reason) for reason in reasons),
        "Language Note": job.get("language_note") or "",
        "Apply URL": job.get("url") or "",
        "Job ID": job.get("id") or "",
        "Job Key": job_key(job),
    }
    return [_cell(values.get(header, "")) for header in headers]


def _headers_from(values: list[list[str]]) -> list[str]:
    if not values:
        return []
    return [str(header).strip() for header in values[0]]


def _validate_headers(headers: list[str]) -> None:
    missing = [header for header in REQUIRED_HEADERS if header not in headers]
    if missing:
        raise SheetSyncError(
            "The sheet is missing required column(s): "
            + ", ".join(missing)
            + ". Restore or rename them exactly; existing rows are never rewritten."
        )


def _existing_keys(headers: list[str], rows: list[list[str]]) -> set[str]:
    index = headers.index("Job Key")
    keys: set[str] = set()
    for row in rows:
        if len(row) > index:
            key = str(row[index]).strip()
            if key:
                keys.add(key)
    return keys


def _ordered_unique_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for job in jobs:
        key = job_key(job)
        current = by_key.get(key)
        if current is None or float(job.get("score") or 0) > float(current.get("score") or 0):
            by_key[key] = job
    return sorted(
        by_key.values(),
        key=lambda job: (
            str(job.get("date_first_seen") or ""),
            -float(job.get("score") or 0),
            int(job.get("id") or 0),
        ),
    )


def sync_jobs_to_worksheet(
    worksheet: Any,
    jobs: list[dict[str, Any]],
    *,
    category_labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Append unseen jobs without touching existing rows or user columns."""
    values = worksheet.get_all_values()
    if not values:
        worksheet.append_row(SHEET_HEADERS, value_input_option="USER_ENTERED")
        headers = list(SHEET_HEADERS)
        existing_keys: set[str] = set()
    else:
        headers = _headers_from(values)
        _validate_headers(headers)
        existing_keys = _existing_keys(headers, values[1:])

    ordered = _ordered_unique_jobs(jobs)
    new_jobs = [job for job in ordered if job_key(job) not in existing_keys]
    rows = [row_for_job(job, headers, category_labels) for job in new_jobs]
    if rows:
        worksheet.append_rows(rows, value_input_option="USER_ENTERED")

    return {
        "status": "ok",
        "appended": len(rows),
        "already_present": len(ordered) - len(rows),
        "total_in_batch": len(ordered),
        "worksheet": getattr(worksheet, "title", ""),
    }


def _spreadsheet_id(config: SpreadsheetConfig) -> str:
    from_environment = os.getenv(config.spreadsheet_id_env, "").strip()
    return from_environment or config.spreadsheet_id.strip()


def _load_credentials(config: SpreadsheetConfig) -> Credentials:
    raw_json = os.getenv(config.service_account_json_env, "").strip()
    if raw_json:
        try:
            info = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise SheetSyncError(
                f"{config.service_account_json_env} is not valid service-account JSON"
            ) from exc
        return Credentials.from_service_account_info(info, scopes=SCOPES)

    file_path = (
        config.service_account_file.strip()
        or os.getenv(config.service_account_file_env, "").strip()
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    )
    if file_path:
        if not os.path.isfile(file_path):
            raise SheetSyncError(f"Google service-account file not found: {file_path}")
        return Credentials.from_service_account_file(file_path, scopes=SCOPES)

    raise SheetSyncError(
        "Google Sheets credentials missing. Set "
        f"{config.service_account_json_env} (full JSON) or "
        f"{config.service_account_file_env} (file path)."
    )


def sync_google_sheet(config: AppConfig, jobs: list[dict[str, Any]]) -> dict[str, Any]:
    settings = config.spreadsheet
    if not settings.enabled:
        return {"status": "disabled"}
    if settings.provider != "google_sheets":
        raise SheetSyncError(f"Unsupported spreadsheet provider: {settings.provider}")

    spreadsheet_id = _spreadsheet_id(settings)
    if not spreadsheet_id:
        raise SheetSyncError(
            f"Set {settings.spreadsheet_id_env} or spreadsheet.spreadsheet_id in config.yaml"
        )

    client = gspread.authorize(_load_credentials(settings))
    try:
        spreadsheet = client.open_by_key(spreadsheet_id)
    except gspread.SpreadsheetNotFound as exc:
        raise SheetSyncError(
            f"Spreadsheet {spreadsheet_id!r} not found. Share it with the service "
            "account email as Editor."
        ) from exc

    try:
        worksheet = spreadsheet.worksheet(settings.worksheet)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title=settings.worksheet,
            rows=max(1000, len(jobs) + 10),
            cols=len(SHEET_HEADERS),
        )

    labels = {
        key: role.label for key, role in config.search.role_categories.items()
    }
    result = sync_jobs_to_worksheet(worksheet, jobs, category_labels=labels)
    result.update(
        {
            "spreadsheet_id": spreadsheet_id,
            "worksheet": settings.worksheet,
            "url": f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit",
        }
    )
    logger.info(
        "Google Sheet synced: %s appended, %s already present",
        result["appended"],
        result["already_present"],
    )
    return result
