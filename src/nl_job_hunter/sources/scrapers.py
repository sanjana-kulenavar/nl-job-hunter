from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import RawJob, parse_datetime
from .base import JobSource, SourceBlocked, SourceContext


@dataclass
class JsonLdJob:
    title: str
    company: str
    location: str
    description: str
    url: str
    date_posted: Any
    salary: str
    remote: bool


def _scan_jsonld(value: Any, found: list[dict[str, Any]]) -> None:
    if isinstance(value, list):
        for item in value:
            _scan_jsonld(item, found)
    elif isinstance(value, dict):
        item_type = value.get("@type")
        types = item_type if isinstance(item_type, list) else [item_type]
        if any(str(t).lower() == "jobposting" for t in types if t):
            found.append(value)
        for child in value.values():
            if isinstance(child, (dict, list)):
                _scan_jsonld(child, found)


def _nextjs_jsonld(html: str) -> list[dict[str, Any]]:
    """Decode ld+json embedded as a JSON string in Next.js script payloads."""
    found: list[dict[str, Any]] = []
    pattern = re.compile(
        r'"type"\s*:\s*"application/ld\+json"\s*,\s*"children"\s*:\s*"((?:\\.|[^"\\])*)"'
    )
    for match in pattern.finditer(html):
        try:
            inner_json = json.loads(f'"{match.group(1)}"')
            payload = json.loads(inner_json)
        except (json.JSONDecodeError, ValueError):
            continue
        _scan_jsonld(payload, found)
    return found


def _embedded_jobpostings(html: str) -> list[dict[str, Any]]:
    """Extract JSON-LD embedded inside Next.js/JS payloads (escaped JSON)."""
    unescaped = html.replace('\\"', '"').replace("\\/", "/")
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in re.finditer(r'"@type"\s*:\s*"JobPosting"', unescaped):
        start = unescaped.rfind('{"@context"', max(0, match.start() - 10000), match.start())
        if start < 0:
            start = unescaped.rfind("{", max(0, match.start() - 10000), match.start())
        if start < 0:
            continue
        try:
            payload, _end = decoder.raw_decode(unescaped[start:])
        except (json.JSONDecodeError, ValueError):
            continue
        marker = json.dumps(payload, sort_keys=True)[:500]
        if marker in seen:
            continue
        seen.add(marker)
        _scan_jsonld(payload, found)
    return found


def extract_jsonld_jobpostings(html: str) -> list[dict[str, Any]]:
    parser = HTMLParser(html)
    found: list[dict[str, Any]] = []
    for node in parser.css('script[type="application/ld+json"]'):
        try:
            payload = json.loads(node.text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        _scan_jsonld(payload, found)
    if not found:
        found = _nextjs_jsonld(html)
    if not found:
        found = _embedded_jobpostings(html)
    return found


def _first_text(value: Any) -> str:
    if isinstance(value, list):
        return next((_first_text(item) for item in value if item), "")
    if isinstance(value, dict):
        for key in ("name", "addressLocality", "addressRegion", "addressCountry"):
            if value.get(key):
                return _first_text(value[key])
    return str(value or "")


def _job_location(value: Any) -> str:
    if isinstance(value, list):
        parts = [_job_location(item) for item in value]
        return "; ".join(part for part in parts if part)
    if isinstance(value, dict):
        address = value.get("address") or value
        if isinstance(address, dict):
            parts = [
                str(address.get("addressLocality") or ""),
                str(address.get("addressRegion") or ""),
                str(address.get("addressCountry") or ""),
            ]
            return ", ".join(part for part in parts if part)
        return str(address or "")
    return str(value or "")


def _salary(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    currency = str(value.get("currency") or "")
    amount = value.get("value", value)
    if isinstance(amount, dict):
        low = amount.get("minValue") or amount.get("value") or ""
        high = amount.get("maxValue") or ""
        unit = amount.get("unitText") or ""
        if low and high and low != high:
            return f"{currency} {low} - {high} {unit}".strip()
        return f"{currency} {low} {unit}".strip()
    return f"{currency} {amount}".strip()


def jsonld_to_raw(job: dict[str, Any], source: str, base_url: str) -> RawJob | None:
    title = str(job.get("title") or "").strip()
    if not title:
        return None
    org = job.get("hiringOrganization") or {}
    company = _first_text(org) if isinstance(org, dict) else str(org or "")
    location = _job_location(job.get("jobLocation"))
    if job.get("jobLocationType") == "TELECOMMUTE":
        location = location or "Remote"
    description = str(job.get("description") or "")
    url = urljoin(base_url, str(job.get("url") or job.get("sameAs") or ""))
    return RawJob(
        source=source,
        source_job_id=str(job.get("identifier") or url),
        url=url,
        title=title,
        company=company,
        location=location,
        description=description,
        posted_at=parse_datetime(job.get("datePosted")),
        salary_text=_salary(job.get("baseSalary")),
        remote=job.get("jobLocationType") == "TELECOMMUTE"
        or "remote" in location.lower(),
        tags=[str(tag) for tag in job.get("industry", [])] if isinstance(job.get("industry"), list) else [],
    ).with_defaults()


def extract_job_links(html: str, base_url: str, pattern: str) -> list[str]:
    parser = HTMLParser(html)
    regex = re.compile(pattern)
    links: list[str] = []
    seen: set[str] = set()
    for anchor in parser.css("a[href]"):
        href = anchor.attributes.get("href") or ""
        absolute = urljoin(base_url, href)
        if regex.search(absolute) and absolute not in seen:
            seen.add(absolute)
            links.append(absolute)
    return links


class GenericJsonLdScraper(JobSource):
    """Polite search-page scraper that maps public JSON-LD JobPosting data."""

    name = "generic"
    search_base = ""
    link_pattern = r"/vacature/"
    use_search_query = True
    max_results_per_query = 8

    def search_url(self, query: str) -> str:
        raise NotImplementedError

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        max_queries = int(settings.get("max_queries", 6))
        max_results = int(settings.get("max_results_per_query", self.max_results_per_query))
        queries = context.queries(max_queries) if self.use_search_query else ["*"]
        jobs: list[RawJob] = []
        seen: set[str] = set()

        for query in queries:
            url = self.search_url(query) if query != "*" else self.search_base
            try:
                response = context.http.get(url, check_robots=True)
            except PermissionError as exc:
                raise SourceBlocked(str(exc)) from exc
            if response.status_code in (401, 403, 429):
                raise SourceBlocked(
                    f"Search page blocked automated access (HTTP {response.status_code})"
                )
            if response.status_code >= 400:
                context.logger.warning("%s search HTTP %s for %s", self.name, response.status_code, url)
                continue

            postings = extract_jsonld_jobpostings(response.text)
            for posting in postings:
                raw = jsonld_to_raw(posting, self.name, url)
                if raw and raw.url and raw.url not in seen:
                    seen.add(raw.url)
                    jobs.append(raw)
            if postings:
                continue

            links = extract_job_links(response.text, url, self.link_pattern)[:max_results]
            for link in links:
                if link in seen:
                    continue
                seen.add(link)
                try:
                    detail = context.http.get(link, check_robots=True)
                except (PermissionError, Exception) as exc:
                    context.logger.debug("%s detail failed for %s: %s", self.name, link, exc)
                    continue
                if detail.status_code >= 400:
                    continue
                details = extract_jsonld_jobpostings(detail.text)
                if details:
                    raw = jsonld_to_raw(details[0], self.name, link)
                    if raw:
                        if not raw.url:
                            raw.url = link
                        jobs.append(raw)
                else:
                    title_node = HTMLParser(detail.text).css_first("h1")
                    if title_node and title_node.text(strip=True):
                        jobs.append(
                            RawJob(
                                source=self.name,
                                source_job_id=link,
                                url=link,
                                title=title_node.text(strip=True),
                                location="Netherlands",
                                description=detail.text[:12000],
                            ).with_defaults()
                        )

        context.logger.info("Fetched %s listings from %s", len(jobs), self.name)
        return jobs
