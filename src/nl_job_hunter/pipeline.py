from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Any

from .config import AppConfig
from .db import Database
from .dedupe import canonicalize_url, deduplicate, is_duplicate, make_fingerprint
from .filters import (
    classify_language,
    evaluate_location,
    evaluate_seniority,
    excluded_title_reason,
    is_evergreen_or_fake_posting,
)
from .http import CachedHttpClient
from .llm import build_llm_classifier
from .models import NormalizedJob, RawJob, posting_date
from .report import generate_report
from .scoring import detect_category, score_job
from .sources import ALL_SOURCES, SourceContext, SourceSkipped

logger = logging.getLogger("nl_job_hunter.pipeline")


class Pipeline:
    def __init__(self, config: AppConfig, *, selected_sources: list[str] | None = None) -> None:
        self.config = config
        self.db = Database(config.database_path, config.app.timezone)
        self.http = CachedHttpClient(config.http, config.cache_path)
        self.llm = build_llm_classifier(config)
        self.selected_sources = selected_sources
        self.today = date.today()

    def _enabled_source_names(self) -> list[str]:
        if self.selected_sources:
            return self.selected_sources
        return [
            name
            for name in ALL_SOURCES
            if self.config.source_enabled(name) or name == "ats"
        ]

    def run(
        self, *, dry_run: bool = False, notify: bool = True, sync_sheet: bool = True
    ) -> dict[str, Any]:
        started = time.time()
        self.today = self.db.today()
        run_id = None if dry_run else self.db.start_run()
        context = SourceContext(
            config=self.config,
            http=self.http,
            logger=logger,
            today=self.today,
        )
        stats: dict[str, Any] = {
            "started_at": self.db.now_iso(),
            "sources": {},
            "fetched": 0,
            "matched_roles": 0,
            "new": 0,
            "duplicates": 0,
            "rejections": {},
            "errors": [],
            "dry_run": dry_run,
        }
        raw_jobs: list[RawJob] = []

        for name in self._enabled_source_names():
            source = ALL_SOURCES.get(name)
            if source is None:
                stats["sources"][name] = {"status": "error", "error": "unknown source"}
                logger.error("Unknown source requested", extra={"source": name})
                continue
            if not self.config.source_enabled(name) and not self.selected_sources:
                continue
            source_start = time.time()
            try:
                logger.info("Fetching source", extra={"source": name})
                fetched = source.fetch(context)
                raw_jobs.extend(fetched)
                stats["sources"][name] = {
                    "status": "ok",
                    "fetched": len(fetched),
                    "duration_ms": round((time.time() - source_start) * 1000),
                }
                logger.info(
                    "Source complete: %s listings", len(fetched), extra={"source": name, "count": len(fetched)}
                )
            except SourceSkipped as exc:
                stats["sources"][name] = {
                    "status": "skipped",
                    "fetched": 0,
                    "reason": str(exc),
                    "duration_ms": round((time.time() - source_start) * 1000),
                }
                logger.warning("Source skipped: %s", exc, extra={"source": name})
            except Exception as exc:
                stats["sources"][name] = {
                    "status": "error",
                    "fetched": 0,
                    "error": str(exc),
                    "duration_ms": round((time.time() - source_start) * 1000),
                }
                stats["errors"].append(f"{name}: {exc}")
                logger.warning("Source failed: %s", exc, extra={"source": name}, exc_info=True)

        stats["fetched"] = len(raw_jobs)
        logger.info("Fetched %s raw listings from %s sources", len(raw_jobs), len(stats["sources"]))

        candidates = self._process(raw_jobs, stats, dry_run=dry_run)
        attributed = context.stats.get("ats_companies")
        if attributed:
            stats["ats_companies"] = attributed

        if dry_run:
            stats["new"] = len(candidates)
            stats["report_paths"] = {}
        else:
            new_jobs = self._persist(candidates, stats)
            report_paths = generate_report(new_jobs, self.config, stats, self.today)
            stats["report_paths"] = {key: str(value) for key, value in report_paths.items()}
            if sync_sheet and self.config.spreadsheet.enabled:
                try:
                    from .sheets import sync_google_sheet

                    jobs_for_sheet = (
                        self.db.list_jobs(status=None, limit=100_000)
                        if self.config.spreadsheet.sync_existing
                        else new_jobs
                    )
                    stats["spreadsheet"] = sync_google_sheet(
                        self.config, jobs_for_sheet
                    )
                except Exception as exc:
                    stats["spreadsheet"] = {"status": "error", "error": str(exc)}
                    logger.warning("Google Sheets sync failed: %s", exc)
            elif sync_sheet:
                stats["spreadsheet"] = {"status": "disabled"}
            else:
                stats["spreadsheet"] = {"status": "skipped"}
            if notify:
                try:
                    from .notify import send_notifications

                    delivery = send_notifications(new_jobs, report_paths, self.config)
                    stats["notifications"] = delivery
                except Exception as exc:
                    stats["notifications"] = {"error": str(exc)}
                    logger.warning("Notification failed: %s", exc)
            if run_id is not None:
                self.db.finish_run(run_id, stats)

        stats["duration_seconds"] = round(time.time() - started, 1)
        stats["http"] = self.http.stats
        stats["llm_calls"] = self.llm.calls if self.llm else 0
        self.http.close()
        return stats

    def _reject(self, stats: dict[str, Any], reason: str) -> None:
        rejections = stats["rejections"]
        rejections[reason] = rejections.get(reason, 0) + 1

    def _process(
        self, raw_jobs: list[RawJob], stats: dict[str, Any], *, dry_run: bool
    ) -> list[NormalizedJob]:
        candidates: list[NormalizedJob] = []
        recent = [] if dry_run else self.db.recent_jobs_for_dedupe(days=120)
        cutoff = self.today - timedelta(days=self.config.search.max_age_days)

        for raw in raw_jobs:
            raw = raw.with_defaults()
            if not raw.title or not raw.url or not raw.company:
                self._reject(stats, "missing required fields")
                continue
            canonical_url = canonicalize_url(raw.url)
            fingerprint = make_fingerprint(raw.company, raw.title, raw.location)
            if not dry_run:
                exact = self.db.find_existing(fingerprint, canonical_url, raw.company)
                if exact:
                    self.db.touch_existing(int(exact["id"]), raw.source)
                    stats["duplicates"] += 1
                    continue

            posted = posting_date(raw.posted_at)
            if posted and posted < cutoff:
                self._reject(stats, "too old")
                continue

            excluded = excluded_title_reason(raw.title, self.config.filters)
            if excluded:
                self._reject(stats, "excluded title")
                logger.debug("Rejected title: %s", excluded)
                continue

            evergreen = is_evergreen_or_fake_posting(
                raw.title, raw.company, raw.description, self.config.filters
            )
            if evergreen:
                self._reject(stats, "evergreen/agency posting")
                logger.debug("Rejected evergreen posting: %s", evergreen)
                continue

            location = evaluate_location(
                raw.location,
                title=raw.title,
                company=raw.company,
                remote=raw.remote,
                company_country=raw.company_country,
                config=self.config.locations,
                scoring=self.config.scoring,
            )
            if not location.allowed:
                self._reject(stats, "location")
                continue

            category, _role = detect_category(raw.title, raw.description, self.config)
            if category is None:
                self._reject(stats, "not a target role")
                continue
            stats["matched_roles"] += 1

            seniority = evaluate_seniority(raw.title, raw.description, self.config.seniority)
            if not seniority.allowed:
                self._reject(stats, "seniority")
                continue

            language = classify_language(
                raw.title,
                raw.description,
                self.config.language,
                category=category,
                llm_classifier=self.llm,
            )
            if language.dutch_required is True:
                self._reject(stats, "dutch required")
                continue
            if language.dutch_required is None:
                self._reject(stats, "language unclear")
                continue

            job = NormalizedJob(
                source=raw.source,
                source_job_id=raw.source_job_id,
                url=raw.url,
                title=raw.title,
                company=raw.company,
                location=raw.location,
                description=raw.description,
                posted_at=raw.posted_at,
                date_posted=posted,
                salary_text=raw.salary_text,
                remote=bool(raw.remote),
                tags=raw.tags,
                company_country=raw.company_country,
                extra={
                    **raw.extra,
                    "canonical_url": canonical_url,
                    "source_query": raw.extra.get("query"),
                },
                fingerprint=fingerprint,
                language_note=language.reason,
                location_tier=location.tier,
                location_city=location.city,
            )
            result = score_job(
                job,
                self.config,
                today=self.today,
                location=location,
                seniority=seniority,
                language_is_plus=language.is_plus,
            )
            if not result.category:
                self._reject(stats, "not a target role")
                continue
            job.category = result.category
            job.score = result.score
            job.reasons = result.reasons
            job.components = result.components
            candidates.append(job)

        unique, dropped = deduplicate(candidates, self.config.dedupe)
        stats["duplicates"] += len(dropped)
        if dropped:
            logger.info("Collapsed %s cross-source duplicates", len(dropped))

        # Check against historical rows fuzzily. Exact matches were skipped above.
        final: list[NormalizedJob] = []
        for job in unique:
            historical = next(
                (existing for existing in recent if is_duplicate(job, existing, self.config.dedupe)),
                None,
            )
            if historical:
                if not dry_run:
                    self.db.touch_existing(int(historical["id"]), job.source, job.score)
                stats["duplicates"] += 1
                continue
            final.append(job)
        return final

    def _persist(
        self, candidates: list[NormalizedJob], stats: dict[str, Any]
    ) -> list[dict[str, Any]]:
        for job in candidates:
            job.date_first_seen = self.today
            try:
                _job_id, created = self.db.upsert_job(job)
                if created:
                    stats["new"] += 1
                else:
                    stats["duplicates"] += 1
            except Exception as exc:
                stats["errors"].append(f"insert {job.title}: {exc}")
                logger.warning("Could not save job %s: %s", job.title, exc)
        new_jobs = self.db.new_jobs_for_report(limit=max(100, self.config.report.top_n * 3))
        logger.info("Run complete: %s new jobs saved", stats["new"])
        return new_jobs


def run_pipeline(
    config: AppConfig,
    *,
    selected_sources: list[str] | None = None,
    dry_run: bool = False,
    notify: bool = True,
    sync_sheet: bool = True,
) -> dict[str, Any]:
    pipeline = Pipeline(config, selected_sources=selected_sources)
    return pipeline.run(dry_run=dry_run, notify=notify, sync_sheet=sync_sheet)
