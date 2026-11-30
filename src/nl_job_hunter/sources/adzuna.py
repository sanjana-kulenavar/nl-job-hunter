from __future__ import annotations

import os

import httpx

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, SourceSkipped

BASE_URL = "https://api.adzuna.com/v1/api/jobs"


class AdzunaSource(JobSource):
    name = "adzuna"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        app_id = os.getenv("ADZUNA_APP_ID", "").strip()
        app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
        if not app_id or not app_key:
            raise SourceSkipped(
                "ADZUNA_APP_ID / ADZUNA_APP_KEY not set; get free keys at developer.adzuna.com"
            )
        settings = context.settings(self.name)
        country = str(settings.get("country", "nl"))
        results_per_page = int(settings.get("results_per_page", 50))
        max_pages = int(settings.get("max_pages", 2))
        max_queries = int(settings.get("max_queries", 18))
        queries = context.queries(max_queries)
        jobs: list[RawJob] = []
        seen: set[str] = set()
        successes = 0
        last_error: Exception | None = None

        for query in queries:
            for page in range(1, max_pages + 1):
                url = f"{BASE_URL}/{country}/search/{page}"
                try:
                    response = context.http.get(
                        url,
                        params={
                            "app_id": app_id,
                            "app_key": app_key,
                            "what": query,
                            "where": "Netherlands",
                            "max_days_old": context.config.search.max_age_days,
                            "results_per_page": results_per_page,
                            "content-type": "application/json",
                        },
                        check_robots=False,
                    )
                    if response.status_code in (401, 403):
                        raise SourceSkipped(
                            f"Adzuna rejected credentials (HTTP {response.status_code})"
                        )
                    response.raise_for_status()
                    payload = response.json()
                except SourceSkipped:
                    raise
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc
                    context.logger.warning("Adzuna query failed (%s): %s", query, exc)
                    break
                successes += 1
                results = payload.get("results", [])
                if not results:
                    break
                for item in results:
                    job_id = str(item.get("id") or item.get("redirect_url") or "")
                    if not job_id or job_id in seen:
                        continue
                    seen.add(job_id)
                    company = str((item.get("company") or {}).get("display_name") or "")
                    location = str((item.get("location") or {}).get("display_name") or "")
                    salary = ""
                    if item.get("salary_min") or item.get("salary_max"):
                        salary = (
                            f"EUR {item.get('salary_min') or ''} - "
                            f"{item.get('salary_max') or ''} per year"
                        )
                    jobs.append(
                        RawJob(
                            source=self.name,
                            source_job_id=job_id,
                            url=str(item.get("redirect_url") or ""),
                            title=str(item.get("title") or ""),
                            company=company,
                            location=location,
                            description=str(item.get("description") or ""),
                            posted_at=parse_datetime(item.get("created")),
                            salary_text=salary,
                            remote="remote" in location.lower(),
                            tags=[query],
                            extra={
                                "contract_time": item.get("contract_time"),
                                "category": (item.get("category") or {}).get("label"),
                                "query": query,
                            },
                        ).with_defaults()
                    )
        if successes == 0 and last_error:
            raise last_error
        context.logger.info("Fetched %s listings from Adzuna", len(jobs))
        return jobs
