from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .dedupe import normalize_company
from .models import NormalizedJob

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    source_job_id TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT DEFAULT '',
    description TEXT DEFAULT '',
    date_posted TEXT,
    date_first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    score REAL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new','applied','ignored','interview','rejected')),
    category TEXT DEFAULT '',
    reasons TEXT DEFAULT '[]',
    components TEXT DEFAULT '{}',
    language_note TEXT DEFAULT '',
    location_tier TEXT DEFAULT '',
    location_city TEXT DEFAULT '',
    salary TEXT DEFAULT '',
    remote INTEGER DEFAULT 0,
    sources TEXT DEFAULT '[]',
    company_country TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_date ON jobs(date_first_seen);
CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(score DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_canonical_url ON jobs(canonical_url);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    stats TEXT DEFAULT '{}',
    error TEXT
);
"""


class Database:
    def __init__(self, path: str | Path, timezone_name: str = "Europe/Amsterdam") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.tz = ZoneInfo(timezone_name)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def init_schema(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    def today(self) -> date:
        return datetime.now(self.tz).date()

    def now_iso(self) -> str:
        return datetime.now(UTC).isoformat()

    # ------------------------------------------------------------------ jobs
    def find_existing(
        self, fingerprint: str, canonical_url: str, company: str = ""
    ) -> sqlite3.Row | None:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT * FROM jobs
                   WHERE fingerprint = ? OR (canonical_url != '' AND canonical_url = ?)
                   ORDER BY id""",
                (fingerprint, canonical_url),
            ).fetchall()
        normalized = normalize_company(company) if company else ""
        for row in rows:
            if row["fingerprint"] == fingerprint:
                return row
            if normalized and normalize_company(row["company"]) != normalized:
                continue
            return row
        return None

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def job_for_dedupe(
        self, fingerprint: str, canonical_url: str, company: str = ""
    ) -> dict[str, Any] | None:
        row = self.find_existing(fingerprint, canonical_url, company)
        return self._row_to_dict(row) if row else None

    def recent_jobs_for_dedupe(self, days: int = 120) -> list[dict[str, Any]]:
        cutoff = (self.today() - timedelta(days=days)).isoformat()
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT * FROM jobs
                   WHERE date_first_seen >= ? AND status != 'ignored'
                   ORDER BY id DESC""",
                (cutoff,),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def upsert_job(self, job: NormalizedJob, run_id: int | None = None) -> tuple[int, bool]:
        """Insert a job, or update the existing row without resurrecting status.

        Returns (job_id, created).
        """
        existing = self.find_existing(
            job.fingerprint, job.extra.get("canonical_url", ""), job.company
        )
        now = self.now_iso()
        today = self.today().isoformat()
        reasons = json.dumps(job.reasons, ensure_ascii=False)
        components = json.dumps(job.components, ensure_ascii=False)
        sources = json.dumps(sorted({job.source}), ensure_ascii=False)

        with self.connect() as connection:
            if existing:
                existing_id = int(existing["id"])
                existing_sources = set(json.loads(existing["sources"] or "[]"))
                existing_sources.add(job.source)
                connection.execute(
                    """UPDATE jobs SET
                         last_seen = ?,
                         score = CASE WHEN ? > score THEN ? ELSE score END,
                         reasons = CASE WHEN ? > score THEN ? ELSE reasons END,
                         components = CASE WHEN ? > score THEN ? ELSE components END,
                         description = CASE WHEN length(?) > length(description)
                                            THEN ? ELSE description END,
                         sources = ?,
                         remote = ?,
                         updated_at = ?
                       WHERE id = ?""",
                    (
                        today,
                        job.score,
                        job.score,
                        job.score,
                        reasons,
                        job.score,
                        components,
                        job.description,
                        job.description,
                        json.dumps(sorted(existing_sources)),
                        int(job.remote),
                        now,
                        existing_id,
                    ),
                )
                return existing_id, False

            cursor = connection.execute(
                """INSERT INTO jobs (
                     fingerprint, source, source_job_id, url, canonical_url, title,
                     company, location, description, date_posted, date_first_seen,
                     last_seen, score, status, category, reasons, components,
                     language_note, location_tier, location_city, salary, remote,
                     sources, company_country, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    job.fingerprint,
                    job.source,
                    job.source_job_id,
                    job.url,
                    job.extra.get("canonical_url", ""),
                    job.title,
                    job.company,
                    job.location,
                    job.description,
                    job.date_posted.isoformat() if job.date_posted else None,
                    today,
                    today,
                    job.score,
                    job.category,
                    reasons,
                    components,
                    job.language_note,
                    job.location_tier,
                    job.location_city,
                    job.salary_text,
                    int(job.remote),
                    sources,
                    job.company_country,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid or 0), True

    def touch_existing(self, job_id: int, source: str, score: float | None = None) -> None:
        """Record another sighting without changing the user's status."""
        with self.connect() as connection:
            row = connection.execute("SELECT sources, score FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return
            sources = set(json.loads(row["sources"] or "[]"))
            sources.add(source)
            connection.execute(
                """UPDATE jobs SET last_seen = ?, sources = ?,
                         score = CASE WHEN ? IS NOT NULL AND ? > score THEN ? ELSE score END,
                         updated_at = ? WHERE id = ?""",
                (
                    self.today().isoformat(),
                    json.dumps(sorted(sources)),
                    score,
                    score or 0,
                    score,
                    self.now_iso(),
                    job_id,
                ),
            )

    def list_jobs(
        self,
        status: str | None = "new",
        limit: int = 50,
        category: str | None = None,
        date_first_seen: date | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if date_first_seen:
            clauses.append("date_first_seen = ?")
            params.append(date_first_seen.isoformat())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM jobs {where} ORDER BY score DESC, id DESC LIMIT ?", params
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def new_jobs_for_report(self, limit: int = 100, since: date | None = None) -> list[dict[str, Any]]:
        since = since or self.today()
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT * FROM jobs
                   WHERE status = 'new' AND date_first_seen >= ?
                   ORDER BY score DESC, date_posted DESC, id DESC
                   LIMIT ?""",
                (since.isoformat(), limit),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def mark_status(self, job_id: int, status: str) -> bool:
        allowed = {"new", "applied", "ignored", "interview", "rejected"}
        if status not in allowed:
            raise ValueError(f"Invalid status {status!r}; choose from {sorted(allowed)}")
        with self.connect() as connection:
            cursor = connection.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, self.now_iso(), job_id),
            )
            return cursor.rowcount > 0

    def status_counts(self) -> dict[str, int]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT status, count(*) AS n FROM jobs GROUP BY status ORDER BY status"
            ).fetchall()
        return {row["status"]: int(row["n"]) for row in rows}

    def count_seen_urls(self) -> int:
        with self.connect() as connection:
            row = connection.execute("SELECT count(*) AS n FROM jobs").fetchone()
        return int(row["n"]) if row else 0

    # ------------------------------------------------------------------ runs
    def start_run(self) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO runs (started_at, status) VALUES (?, 'running')", (self.now_iso(),)
            )
            return int(cursor.lastrowid or 0)

    def finish_run(self, run_id: int, stats: dict[str, Any], error: str | None = None) -> None:
        with self.connect() as connection:
            connection.execute(
                """UPDATE runs SET finished_at = ?, status = ?, stats = ?, error = ?
                   WHERE id = ?""",
                (
                    self.now_iso(),
                    "failed" if error else "success",
                    json.dumps(stats, ensure_ascii=False, default=str),
                    error,
                    run_id,
                ),
            )

    def recent_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["stats"] = json.loads(item.get("stats") or "{}")
            result.append(item)
        return result

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key in ("reasons", "components", "sources"):
            try:
                item[key] = json.loads(item.get(key) or ("[]" if key == "sources" else "{}"))
            except (json.JSONDecodeError, TypeError):
                item[key] = [] if key == "sources" else {}
        item["remote"] = bool(item.get("remote"))
        return item
