from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from datetime import UTC, datetime, timedelta
from typing import Any

from ..config import load_companies
from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext, SourceSkipped, probable_netherlands


def _title_relevant(title: str, context: SourceContext) -> bool:
    lowered = title.lower()
    for role in context.config.search.role_categories.values():
        if any(keyword.lower() in lowered for keyword in role.title_keywords):
            return True
    return False


def _location_relevant(location: str, entry: dict[str, Any]) -> bool:
    location_lower = (location or "").lower()
    if not location:
        return True
    if probable_netherlands(location):
        return True
    if "remote" in location_lower:
        return True
    country = str(entry.get("country") or "").upper()
    if country in {"NL", "NETHERLANDS", "NEDERLAND"} and not location:
        return True
    return False


def _join_location(*parts: Any) -> str:
    """Join location components without repeating city/country fragments."""
    country_aliases = {"nl": "Netherlands", "de": "Germany", "be": "Belgium"}
    values: list[str] = []
    for part in parts:
        value = str(part or "").strip()
        if not value:
            continue
        value = country_aliases.get(value.lower(), value)
        existing = ", ".join(values).lower()
        if value.lower() in existing:
            continue
        values.append(value)
    return ", ".join(values)


def _relative_posted(value: str | None) -> datetime | None:
    if not value:
        return None
    lowered = value.lower()
    now = datetime.now(UTC)
    if "today" in lowered or "just posted" in lowered:
        return now
    if "yesterday" in lowered:
        return now - timedelta(days=1)
    match = re.search(r"(\d+)\+?\s*(day|week|month)s?\s*ago", lowered)
    if match:
        number = int(match.group(1))
        unit = match.group(2)
        days = number * {"day": 1, "week": 7, "month": 30}[unit]
        return now - timedelta(days=days)
    return None


class ATSAdapter(ABC):
    platform = "base"

    @abstractmethod
    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        raise NotImplementedError

    @staticmethod
    def token(entry: dict[str, Any]) -> str:
        token = str(entry.get("token") or entry.get("slug") or "").strip()
        if not token:
            raise SourceSkipped("Missing ATS token")
        return token

    @staticmethod
    def make_job(
        entry: dict[str, Any],
        *,
        source_job_id: str,
        url: str,
        title: str,
        location: str,
        description: str,
        posted_at: Any = None,
        salary: str = "",
        remote: bool = False,
        tags: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> RawJob:
        return RawJob(
            source="ats",
            source_job_id=source_job_id,
            url=url,
            title=title,
            company=str(entry.get("name") or ""),
            location=location,
            description=description,
            posted_at=parse_datetime(posted_at),
            salary_text=salary,
            remote=remote,
            tags=tags or [],
            company_country=str(entry.get("country") or "") or None,
            extra={
                "ats_platform": entry.get("ats"),
                **(extra or {}),
            },
        ).with_defaults()


class GreenhouseAdapter(ATSAdapter):
    platform = "greenhouse"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
            params={"content": "true"},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Greenhouse board not found for {token}")
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json().get("jobs", []):
            title = str(item.get("title") or "")
            if not title:
                continue
            location = str((item.get("location") or {}).get("name") or "")
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=str(item.get("id") or item.get("absolute_url") or ""),
                    url=str(item.get("absolute_url") or ""),
                    title=title,
                    location=location,
                    description=str(item.get("content") or ""),
                    posted_at=item.get("first_published") or item.get("updated_at"),
                    remote="remote" in location.lower(),
                    tags=[str(meta.get("value") or "") for meta in item.get("metadata") or [] if meta.get("value")],
                )
            )
        return jobs


class LeverAdapter(ATSAdapter):
    platform = "lever"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://api.lever.co/v0/postings/{token}",
            params={"mode": "json"},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Lever board not found for {token}")
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json():
            categories = item.get("categories") or {}
            location = str(categories.get("location") or "")
            description = (
                str(item.get("descriptionPlain") or item.get("description") or "")
                + "\n"
                + str(item.get("additionalPlain") or item.get("additional") or "")
            )
            salary = ""
            salary_range = item.get("salaryRange") or {}
            if salary_range:
                salary = (
                    f"{salary_range.get('currency') or ''} "
                    f"{salary_range.get('min') or ''} - {salary_range.get('max') or ''} "
                    f"{salary_range.get('interval') or ''}"
                ).strip()
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=str(item.get("id") or ""),
                    url=str(item.get("hostedUrl") or ""),
                    title=str(item.get("text") or ""),
                    location=location,
                    description=description,
                    posted_at=item.get("createdAt"),
                    salary=salary,
                    remote=str(item.get("workplaceType") or "").lower() == "remote"
                    or "remote" in location.lower(),
                    tags=[str(categories.get("team") or ""), str(categories.get("commitment") or "")],
                )
            )
        return jobs


class AshbyAdapter(ATSAdapter):
    platform = "ashby"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{token}",
            params={"includeCompensation": "true"},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Ashby board not found for {token}")
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json().get("jobs", []):
            if not item.get("isListed", True):
                continue
            location = str(item.get("location") or "")
            secondary = item.get("secondaryLocations") or []
            if secondary:
                location += " / " + " / ".join(
                    str(place.get("location") if isinstance(place, dict) else place)
                    for place in secondary
                )
            salary = ""
            compensation = item.get("compensation") or {}
            if isinstance(compensation, dict):
                salary = str(
                    compensation.get("compensationTierSummary")
                    or compensation.get("summary")
                    or ""
                )
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=str(item.get("id") or item.get("jobUrl") or ""),
                    url=str(item.get("jobUrl") or item.get("applyUrl") or ""),
                    title=str(item.get("title") or ""),
                    location=location,
                    description=str(item.get("descriptionHtml") or item.get("descriptionPlain") or ""),
                    posted_at=item.get("publishedAt"),
                    salary=salary,
                    remote=bool(item.get("isRemote")) or "remote" in location.lower(),
                    tags=[str(item.get("department") or ""), str(item.get("team") or "")],
                )
            )
        return jobs


class WorkableAdapter(ATSAdapter):
    platform = "workable"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://apply.workable.com/api/v1/widget/accounts/{token}",
            params={"details": "true"},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Workable board not found for {token}")
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json().get("jobs", []):
            location_data = item.get("location") or {}
            if isinstance(location_data, dict):
                location = ", ".join(
                    str(location_data.get(key) or "")
                    for key in ("city", "region", "country")
                    if location_data.get(key)
                )
            else:
                location = str(location_data)
            description = "\n".join(
                str(item.get(key) or "")
                for key in ("description", "requirements", "benefits")
                if item.get(key)
            )
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=str(item.get("shortcode") or item.get("id") or ""),
                    url=str(item.get("url") or item.get("shortlink") or ""),
                    title=str(item.get("title") or ""),
                    location=location,
                    description=description,
                    posted_at=item.get("created_at") or item.get("published_on"),
                    remote=bool(item.get("telecommuting")) or "remote" in location.lower(),
                    tags=[str(item.get("department") or "")],
                )
            )
        return jobs


class SmartRecruitersAdapter(ATSAdapter):
    platform = "smartrecruiters"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        max_jobs = int(context.config.ats.max_per_company)
        response = context.http.get(
            f"https://api.smartrecruiters.com/v1/companies/{token}/postings",
            params={"limit": min(100, max_jobs)},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"SmartRecruiters board not found for {token}")
        response.raise_for_status()
        payload = response.json()
        if not payload.get("totalFound"):
            raise SourceSkipped(f"SmartRecruiters board empty/inactive for {token}")
        jobs: list[RawJob] = []
        for item in payload.get("content", []):
            title = str(item.get("name") or "")
            location_data = item.get("location") or {}
            location = str(location_data.get("fullLocation") or "") or ", ".join(
                str(location_data.get(key) or "")
                for key in ("city", "region", "country")
                if location_data.get(key)
            )
            if not _title_relevant(title, context):
                continue
            if not _location_relevant(location, entry):
                continue
            description = ""
            posting_id = str(item.get("id") or item.get("uuid") or "")
            try:
                detail = context.http.get(
                    f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{posting_id}",
                    check_robots=False,
                )
                if detail.status_code == 200:
                    sections = ((detail.json().get("jobAd") or {}).get("sections") or {})
                    description = "\n".join(
                        str(section.get("text") or "")
                        for section in sections.values()
                        if isinstance(section, dict)
                    )
            except Exception as exc:
                context.logger.debug("SmartRecruiters detail failed (%s): %s", posting_id, exc)
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=posting_id,
                    url=f"https://jobs.smartrecruiters.com/{token}/{posting_id}",
                    title=title,
                    location=location,
                    description=description,
                    posted_at=item.get("releasedDate"),
                    remote=bool(location_data.get("remote")),
                    tags=[str((item.get("department") or {}).get("label") or "")],
                )
            )
        return jobs


class RecruiteeAdapter(ATSAdapter):
    platform = "recruitee"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://{token}.recruitee.com/api/offers/", check_robots=False
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Recruitee board not found for {token}")
        response.raise_for_status()
        jobs: list[RawJob] = []
        for item in response.json().get("offers", []):
            location = _join_location(
                item.get("location"), item.get("city"), item.get("country_code")
            )
            description = "\n".join(
                str(item.get(key) or "")
                for key in ("description", "requirements")
                if item.get(key)
            )
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=str(item.get("id") or item.get("slug") or ""),
                    url=str(item.get("careers_url") or item.get("careers_apply_url") or ""),
                    title=str(item.get("title") or ""),
                    location=location,
                    description=description,
                    posted_at=item.get("created_at") or item.get("published_at"),
                    remote=bool(item.get("remote")) or "remote" in location.lower(),
                    tags=[str(item.get("department") or "")],
                )
            )
        return jobs


class PersonioAdapter(ATSAdapter):
    platform = "personio"

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        token = self.token(entry)
        response = context.http.get(
            f"https://{token}.jobs.personio.de/xml",
            params={"language": "en"},
            check_robots=False,
        )
        if response.status_code == 404:
            raise SourceSkipped(f"Personio board not found for {token}")
        response.raise_for_status()
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError as exc:
            raise SourceSkipped(f"Personio feed could not be parsed for {token}: {exc}") from exc
        jobs: list[RawJob] = []
        for position in root.findall(".//position"):
            position_id = position.findtext("id") or ""
            title = position.findtext("name") or ""
            if not position_id or not title:
                continue
            office = position.findtext("office") or ""
            descriptions = []
            for desc in position.findall(".//jobDescription"):
                descriptions.append(
                    f"{desc.findtext('name') or ''}\n{desc.findtext('value') or ''}"
                )
            jobs.append(
                self.make_job(
                    entry,
                    source_job_id=position_id,
                    url=f"https://{token}.jobs.personio.de/job/{position_id}",
                    title=title,
                    location=office,
                    description="\n".join(descriptions),
                    posted_at=position.findtext("createdAt"),
                    remote="remote" in office.lower(),
                    tags=[
                        position.findtext("department") or "",
                        position.findtext("recruitingCategory") or "",
                    ],
                )
            )
        return jobs


class WorkdayAdapter(ATSAdapter):
    platform = "workday"

    def _base(self, entry: dict[str, Any]) -> tuple[str, str, str, str]:
        tenant = str(entry.get("tenant") or entry.get("token") or "").strip()
        site = str(entry.get("site") or "External").strip()
        wd = str(entry.get("wd") or "wd3").strip()
        host = str(entry.get("host") or f"https://{tenant}.{wd}.myworkdayjobs.com").rstrip("/")
        if not tenant:
            raise SourceSkipped("Missing Workday tenant")
        api = f"{host}/wday/cxs/{tenant}/{site}/jobs"
        return tenant, site, wd, api

    def fetch(self, entry: dict[str, Any], context: SourceContext) -> list[RawJob]:
        tenant, site, wd, api_url = self._base(entry)
        max_jobs = int(context.config.ats.max_per_company)
        response = context.http.post(
            api_url,
            json_body={
                "appliedFacets": {},
                "limit": min(20, max_jobs),
                "offset": 0,
                "searchText": "",
            },
            check_robots=False,
        )
        if response.status_code in (404, 422):
            raise SourceSkipped(f"Workday endpoint not found for {tenant}/{site}")
        response.raise_for_status()
        payload = response.json()
        results: list[RawJob] = []
        host = str(entry.get("host") or f"https://{tenant}.{wd}.myworkdayjobs.com").rstrip("/")
        for item in payload.get("jobPostings", []):
            title = str(item.get("title") or "")
            if not title or not _title_relevant(title, context):
                continue
            location = str(item.get("locationsText") or "")
            if not _location_relevant(location, entry):
                continue
            external_path = str(item.get("externalPath") or "")
            description = ""
            try:
                detail = context.http.get(
                    f"{host}/wday/cxs/{tenant}/{site}{external_path}",
                    check_robots=False,
                )
                if detail.status_code == 200:
                    info = detail.json().get("jobPostingInfo") or {}
                    description = str(info.get("jobDescription") or "")
            except Exception as exc:
                context.logger.debug("Workday detail failed (%s): %s", external_path, exc)
            public_url = f"{host}/{site}{external_path}"
            results.append(
                self.make_job(
                    entry,
                    source_job_id=external_path or str(item.get("title") or ""),
                    url=public_url,
                    title=title,
                    location=location,
                    description=description,
                    posted_at=_relative_posted(item.get("postedOn")) or item.get("startDate"),
                    remote="remote" in location.lower(),
                )
            )
        return results


ADAPTERS: dict[str, ATSAdapter] = {
    "greenhouse": GreenhouseAdapter(),
    "lever": LeverAdapter(),
    "ashby": AshbyAdapter(),
    "workable": WorkableAdapter(),
    "smartrecruiters": SmartRecruitersAdapter(),
    "recruitee": RecruiteeAdapter(),
    "personio": PersonioAdapter(),
    "workday": WorkdayAdapter(),
}

DISCOVERY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([A-Za-z0-9_-]+)")),
    ("lever", re.compile(r"jobs\.lever\.co/([A-Za-z0-9_-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)")),
    ("smartrecruiters", re.compile(r"careers\.smartrecruiters\.com/([A-Za-z0-9_-]+)")),
    ("recruitee", re.compile(r"([A-Za-z0-9_-]+)\.recruitee\.com")),
    ("personio", re.compile(r"([A-Za-z0-9_-]+)\.jobs\.personio\.(?:de|com)")),
]
WORKDAY_PATTERN = re.compile(
    r"https://([A-Za-z0-9_-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-zA-Z]{2}-[A-Z]{2}/)?([^/\"'?#]+)"
)


def discover_ats(entry: dict[str, Any], context: SourceContext) -> dict[str, Any] | None:
    careers_url = str(entry.get("careers_url") or "")
    if not careers_url:
        return None
    try:
        response = context.http.get(careers_url, check_robots=True)
    except Exception as exc:
        context.logger.debug("ATS discovery failed for %s: %s", entry.get("name"), exc)
        return None
    if response.status_code >= 400:
        return None
    text = response.text
    for platform, pattern in DISCOVERY_PATTERNS:
        match = pattern.search(text)
        if match:
            return {**entry, "ats": platform, "token": match.group(1)}
    match = WORKDAY_PATTERN.search(text)
    if match:
        tenant, wd, site = match.groups()
        return {
            **entry,
            "ats": "workday",
            "tenant": tenant,
            "wd": wd,
            "site": site,
        }
    return None


class ATSSource(JobSource):
    name = "ats"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        if not context.config.ats.enabled:
            raise SourceSkipped("ATS source disabled in config")
        path = context.config.resolve_path(context.config.ats.companies_file)
        entries = load_companies(path)
        if context.config.ats.max_companies:
            entries = entries[: context.config.ats.max_companies]
        jobs: list[RawJob] = []
        company_stats: dict[str, Any] = context.stats.setdefault("ats_companies", {})
        for entry in entries:
            name = str(entry.get("name") or "")
            platform = str(entry.get("ats") or "auto")
            if platform in {"none", "manual"}:
                continue
            try:
                resolved = entry
                if platform == "auto" or not entry.get("token"):
                    discovered = discover_ats(entry, context)
                    if not discovered:
                        company_stats[name] = "no ATS discovered"
                        continue
                    resolved = discovered
                    platform = str(resolved.get("ats") or "")
                adapter = ADAPTERS.get(platform)
                if not adapter:
                    company_stats[name] = f"unsupported ATS: {platform}"
                    continue
                fetched = adapter.fetch(resolved, context)
                fetched = fetched[: context.config.ats.max_per_company]
                fetched = [
                    job
                    for job in fetched
                    if _title_relevant(job.title, context)
                    and (
                        _location_relevant(job.location, entry)
                        or not job.location
                    )
                ]
                jobs.extend(fetched)
                company_stats[name] = f"ok: {len(fetched)} relevant"
                context.logger.info("%s (%s): %s relevant jobs", name, platform, len(fetched))
            except SourceSkipped as exc:
                company_stats[name] = f"skipped: {exc}"
                context.logger.debug("ATS %s skipped: %s", name, exc)
            except Exception as exc:
                company_stats[name] = f"error: {exc}"
                context.logger.warning("ATS %s failed: %s", name, exc)
        context.logger.info("Fetched %s listings across %s ATS companies", len(jobs), len(entries))
        return jobs
