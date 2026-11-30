from __future__ import annotations

import os

import httpx

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, SourceSkipped

DEFAULT_API_BASE = "https://jooble.org/api"


class JoobleSource(JobSource):
    name = "jooble"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        api_key = os.getenv("JOOBLE_API_KEY", "").strip()
        if not api_key:
            raise SourceSkipped("JOOBLE_API_KEY not set; get a key at jooble.org/api/about")
        settings = context.settings(self.name)
        base = os.getenv("JOOBLE_API_URL", DEFAULT_API_BASE).rstrip("/")
        location = str(settings.get("location", "Netherlands"))
        max_pages = int(settings.get("max_pages", 2))
        max_queries = int(settings.get("max_queries", 18))
        jobs: list[RawJob] = []
        seen: set[str] = set()
        successes = 0
        last_error: Exception | None = None

        for query in context.queries(max_queries):
            for page in range(1, max_pages + 1):
                try:
                    response = context.http.post(
                        f"{base}/{api_key}",
                        json_body={
                            "keywords": query,
                            "location": location,
                            "page": str(page),
                        },
                        check_robots=False,
                    )
                    if response.status_code in (401, 403):
                        raise SourceSkipped(
                            f"Jooble rejected credentials (HTTP {response.status_code})"
                        )
                    response.raise_for_status()
                    payload = response.json()
                except SourceSkipped:
                    raise
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc
                    context.logger.warning("Jooble query failed (%s): %s", query, exc)
                    break
                successes += 1
                results = payload.get("jobs", [])
                if not results:
                    break
                for item in results:
                    link = str(item.get("link") or "")
                    job_id = str(item.get("id") or link)
                    if not job_id or job_id in seen:
                        continue
                    seen.add(job_id)
                    location_text = str(item.get("location") or "")
                    jobs.append(
                        RawJob(
                            source=self.name,
                            source_job_id=job_id,
                            url=link,
                            title=str(item.get("title") or ""),
                            company=str(item.get("company") or ""),
                            location=location_text,
                            description=str(item.get("snippet") or ""),
                            posted_at=parse_datetime(item.get("updated")),
                            salary_text=str(item.get("salary") or ""),
                            remote="remote" in location_text.lower(),
                            tags=[query],
                            extra={"job_type": item.get("type"), "query": query},
                        ).with_defaults()
                    )
        if successes == 0 and last_error:
            raise last_error
        context.logger.info("Fetched %s listings from Jooble", len(jobs))
        return jobs
