from __future__ import annotations

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, probable_netherlands

BASE_URL = "https://jobicy.com/api/v2/remote-jobs"


class JobicySource(JobSource):
    name = "jobicy"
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
            params={
                "count": int(settings.get("count", 50)),
                "geo": str(settings.get("geo", "netherlands")),
            },
            check_robots=False,
        )
        response.raise_for_status()
        payload = response.json()
        jobs: list[RawJob] = []
        for item in payload.get("jobs", []):
            company = str(item.get("companyName") or "")
            geo = str(item.get("jobGeo") or "")
            if not probable_netherlands(geo) and not self._is_known_nl_company(
                company, context
            ):
                continue
            salary = ""
            if item.get("annualSalaryMin") or item.get("annualSalaryMax"):
                salary = (
                    f"{item.get('salaryCurrency') or 'EUR'} "
                    f"{item.get('annualSalaryMin') or ''} - "
                    f"{item.get('annualSalaryMax') or ''} per year"
                )
            jobs.append(
                RawJob(
                    source=self.name,
                    source_job_id=str(item.get("id") or item.get("jobSlug") or ""),
                    url=str(item.get("url") or ""),
                    title=str(item.get("jobTitle") or ""),
                    company=company,
                    location=geo or "Remote",
                    description=str(item.get("jobDescription") or item.get("jobExcerpt") or ""),
                    posted_at=parse_datetime(item.get("pubDate")),
                    salary_text=salary,
                    remote=True,
                    tags=[str(tag) for tag in item.get("jobIndustry", [])],
                    extra={"job_level": item.get("jobLevel"), "job_type": item.get("jobType")},
                ).with_defaults()
            )
        context.logger.info("Fetched %s NL-relevant listings from Jobicy", len(jobs))
        return jobs
