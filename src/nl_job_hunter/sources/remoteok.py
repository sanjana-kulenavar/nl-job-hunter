from __future__ import annotations

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, probable_netherlands

BASE_URL = "https://remoteok.com/api"


class RemoteOKSource(JobSource):
    name = "remoteok"
    api = True

    def _is_known_nl_company(self, company: str, context: SourceContext) -> bool:
        company_lower = company.lower()
        return any(
            known.lower() in company_lower or company_lower in known.lower()
            for known in context.config.locations.known_nl_employers
            if known
        )

    def fetch(self, context: SourceContext) -> list[RawJob]:
        response = context.http.get(BASE_URL, check_robots=False)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            return []
        jobs: list[RawJob] = []
        for item in payload:
            if not isinstance(item, dict) or "position" not in item:
                continue
            company = str(item.get("company") or "")
            location = str(item.get("location") or "")
            if not probable_netherlands(location) and not self._is_known_nl_company(
                company, context
            ):
                continue
            salary = ""
            if item.get("salary_min") or item.get("salary_max"):
                salary = (
                    f"USD {item.get('salary_min') or ''} - "
                    f"{item.get('salary_max') or ''} per year"
                )
            jobs.append(
                RawJob(
                    source=self.name,
                    source_job_id=str(item.get("id") or item.get("slug") or ""),
                    url=str(item.get("url") or f"https://remoteok.com/remote-jobs/{item.get('slug', '')}"),
                    title=str(item.get("position") or ""),
                    company=company,
                    location=location or "Remote",
                    description=str(item.get("description") or ""),
                    posted_at=parse_datetime(item.get("epoch") or item.get("date")),
                    salary_text=salary,
                    remote=True,
                    tags=[str(tag) for tag in item.get("tags", [])],
                ).with_defaults()
            )
        context.logger.info("Fetched %s NL-relevant listings from Remote OK", len(jobs))
        return jobs
