from __future__ import annotations

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, probable_netherlands

BASE_URL = "https://remotive.com/api/remote-jobs"


class RemotiveSource(JobSource):
    name = "remotive"
    api = True

    def _is_known_nl_company(self, company: str, context: SourceContext) -> bool:
        company_lower = company.lower()
        return any(
            known.lower() in company_lower or company_lower in known.lower()
            for known in context.config.locations.known_nl_employers
            if known
        )

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        response = context.http.get(
            BASE_URL,
            params={"limit": int(settings.get("limit", 100))},
            check_robots=False,
        )
        response.raise_for_status()
        payload = response.json()
        jobs: list[RawJob] = []
        for item in payload.get("jobs", []):
            company = str(item.get("company_name") or "")
            restriction = str(item.get("candidate_required_location") or "")
            allowed_location = probable_netherlands(restriction) or any(
                cue in restriction.lower() for cue in ("worldwide", "europe", "emea")
            )
            if not allowed_location:
                continue
            if (
                not probable_netherlands(restriction)
                and not self._is_known_nl_company(company, context)
            ):
                continue
            location = "Netherlands" if probable_netherlands(restriction) else f"Remote - {restriction}"
            jobs.append(
                RawJob(
                    source=self.name,
                    source_job_id=str(item.get("id") or ""),
                    url=str(item.get("url") or ""),
                    title=str(item.get("title") or ""),
                    company=company,
                    location=location,
                    description=str(item.get("description") or ""),
                    posted_at=parse_datetime(item.get("publication_date")),
                    salary_text=str(item.get("salary") or ""),
                    remote=True,
                    tags=[str(tag) for tag in item.get("tags", [])],
                    extra={
                        "job_type": item.get("job_type"),
                        "category": item.get("category"),
                        "candidate_required_location": restriction,
                    },
                ).with_defaults()
            )
        context.logger.info("Fetched %s NL-relevant listings from Remotive", len(jobs))
        return jobs
