from __future__ import annotations

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, probable_netherlands

BASE_URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowSource(JobSource):
    name = "arbeitnow"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        max_pages = int(settings.get("max_pages", 3))
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for page in range(1, max_pages + 1):
            response = context.http.get(
                BASE_URL, params={"page": page}, check_robots=False
            )
            response.raise_for_status()
            payload = response.json()
            items = payload.get("data", [])
            if not items:
                break
            for item in items:
                location = str(item.get("location") or "")
                if not probable_netherlands(location):
                    continue
                slug = str(item.get("slug") or item.get("url") or "")
                if not slug or slug in seen:
                    continue
                seen.add(slug)
                jobs.append(
                    RawJob(
                        source=self.name,
                        source_job_id=slug,
                        url=str(item.get("url") or f"https://www.arbeitnow.com/view/{slug}"),
                        title=str(item.get("title") or ""),
                        company=str(item.get("company_name") or ""),
                        location=location,
                        description=str(item.get("description") or ""),
                        posted_at=parse_datetime(item.get("created_at")),
                        remote=bool(item.get("remote")),
                        tags=[str(tag) for tag in item.get("tags", [])],
                        extra={"job_types": item.get("job_types", [])},
                    ).with_defaults()
                )
            if not payload.get("links", {}).get("next"):
                break
        context.logger.info("Fetched %s Netherlands listings from Arbeitnow", len(jobs))
        return jobs
