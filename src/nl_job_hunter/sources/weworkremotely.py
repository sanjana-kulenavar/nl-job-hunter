from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext

DEFAULT_FEEDS = [
    "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-data-jobs.rss",
]


class WeWorkRemotelySource(JobSource):
    name = "weworkremotely"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        feeds = settings.get("feeds") or DEFAULT_FEEDS
        jobs: list[RawJob] = []
        seen: set[str] = set()
        for feed in feeds:
            try:
                response = context.http.get(str(feed), check_robots=False)
                response.raise_for_status()
                root = ET.fromstring(response.content)
            except Exception as exc:
                context.logger.warning("WWR feed failed (%s): %s", feed, exc)
                continue
            for item in root.findall(".//item"):
                title_raw = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                guid = (item.findtext("guid") or link).strip()
                if not title_raw or not link or guid in seen:
                    continue
                seen.add(guid)
                company = ""
                title = title_raw
                if ":" in title_raw:
                    possible_company, possible_title = title_raw.split(":", 1)
                    if 1 < len(possible_company) < 80:
                        company = possible_company.strip()
                        title = possible_title.strip()
                region = (
                    item.findtext("{http://www.w3.org/2005/Atom}region")
                    or item.findtext("region")
                    or "Remote"
                ).strip()
                description = item.findtext("description") or ""
                jobs.append(
                    RawJob(
                        source=self.name,
                        source_job_id=guid,
                        url=link,
                        title=title,
                        company=company or "Unknown employer",
                        location=region or "Remote",
                        description=description,
                        posted_at=parse_datetime(item.findtext("pubDate")),
                        remote=True,
                        tags=["remote"],
                    ).with_defaults()
                )
        # WWR is global; keep likely-relevant titles to avoid 200+ noise rows.
        relevant = re.compile(
            r"\b(data|analyst|analytics|bi|business intelligence|sql|etl|oracle|database|"
            r"reporting|trainee|graduate|entry.level|master data)\b",
            re.IGNORECASE,
        )
        jobs = [job for job in jobs if relevant.search(job.title)]
        context.logger.info("Fetched %s potentially relevant listings from WWR", len(jobs))
        return jobs
