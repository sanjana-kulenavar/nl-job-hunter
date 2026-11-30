from __future__ import annotations

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext

BASE_URL = "https://himalayas.app/jobs/api"


class HimalayasSource(JobSource):
    name = "himalayas"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        max_pages = int(settings.get("max_pages", 3))
        page_size = int(settings.get("page_size", 50))
        jobs: list[RawJob] = []
        seen: set[str] = set()
        cursor: str | None = None
        for _ in range(max_pages):
            params: dict[str, str | int] = {"limit": page_size}
            if cursor:
                params["cursor"] = cursor
            response = context.http.get(BASE_URL, params=params, check_robots=False)
            response.raise_for_status()
            payload = response.json()
            items = payload.get("jobs", [])
            if not items:
                break
            for item in items:
                restrictions = [
                    str(value) for value in (item.get("locationRestrictions") or [])
                ]
                if not any(
                    value.lower() in {"netherlands", "nederland"}
                    for value in restrictions
                ):
                    continue
                guid = str(item.get("guid") or item.get("applicationLink") or "")
                if not guid or guid in seen:
                    continue
                seen.add(guid)
                salary = ""
                if item.get("minSalary") or item.get("maxSalary"):
                    currency = item.get("currency") or "EUR"
                    salary = (
                        f"{currency} {item.get('minSalary') or ''} - "
                        f"{item.get('maxSalary') or ''} {item.get('salaryPeriod') or 'year'}"
                    )
                jobs.append(
                    RawJob(
                        source=self.name,
                        source_job_id=guid,
                        url=str(item.get("applicationLink") or item.get("guid") or ""),
                        title=str(item.get("title") or ""),
                        company=str(item.get("companyName") or ""),
                        location="Netherlands",
                        description=str(item.get("description") or ""),
                        posted_at=parse_datetime(item.get("pubDate")),
                        salary_text=salary,
                        remote=True,
                        tags=[str(tag) for tag in item.get("categories", [])],
                        extra={
                            "location_restrictions": restrictions,
                            "seniority": item.get("seniority", []),
                            "employment_type": item.get("employmentType"),
                        },
                    ).with_defaults()
                )
            cursor = payload.get("nextCursor")
            if not cursor:
                break
        context.logger.info("Fetched %s Netherlands-restricted listings from Himalayas", len(jobs))
        return jobs
