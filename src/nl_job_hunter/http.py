from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from .config import HttpConfig

logger = logging.getLogger("nl_job_hunter.http")


@dataclass
class HttpResponse:
    url: str
    status_code: int
    content: bytes
    headers: dict[str, str] = field(default_factory=dict)
    from_cache: bool = False

    @property
    def text(self) -> str:
        encoding = "utf-8"
        content_type = self.headers.get("content-type", "")
        if "charset=" in content_type:
            encoding = content_type.split("charset=", 1)[1].split(";")[0].strip() or "utf-8"
        try:
            return self.content.decode(encoding, errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code} for {self.url}",
                request=httpx.Request("GET", self.url),
                response=httpx.Response(self.status_code, content=self.content),
            )


class CachedHttpClient:
    """Polite synchronous HTTP client with disk cache, retries and rate limits."""

    def __init__(self, config: HttpConfig, cache_dir: str | Path) -> None:
        self.config = config
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._client = httpx.Client(
            headers={
                "User-Agent": config.user_agent,
                "Accept": "application/json,text/html,application/xml,text/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9,nl;q=0.5",
            },
            timeout=config.timeout_seconds,
            follow_redirects=True,
        )
        self.stats: dict[str, int] = {
            "requests": 0,
            "cache_hits": 0,
            "retries": 0,
            "errors": 0,
            "robots_blocked": 0,
        }

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> CachedHttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _cache_file(self, key: str) -> Path:
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def _read_cache(self, key: str) -> HttpResponse | None:
        path = self._cache_file(key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            created = datetime.fromisoformat(payload["created_at"])
            if datetime.now(UTC) - created > timedelta(
                seconds=self.config.cache_ttl_seconds
            ):
                return None
            import base64

            return HttpResponse(
                url=payload["url"],
                status_code=payload["status_code"],
                content=base64.b64decode(payload["content"]),
                headers=payload.get("headers", {}),
                from_cache=True,
            )
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return None

    def _write_cache(self, key: str, response: HttpResponse) -> None:
        if response.status_code >= 400:
            return
        import base64

        payload = {
            "created_at": datetime.now(UTC).isoformat(),
            "url": response.url,
            "status_code": response.status_code,
            "headers": response.headers,
            "content": base64.b64encode(response.content).decode("ascii"),
        }
        try:
            self._cache_file(key).write_text(json.dumps(payload), encoding="utf-8")
        except OSError as exc:
            logger.debug("Could not write cache for %s: %s", response.url, exc)

    def _respect_rate_limit(self, url: str) -> None:
        domain = urlparse(url).netloc
        now = time.monotonic()
        last = self._last_request.get(domain, 0.0)
        wait = self.config.rate_limit_seconds - (now - last)
        if wait > 0:
            time.sleep(wait)
        self._last_request[domain] = time.monotonic()

    def robots_allowed(self, url: str) -> bool:
        if not self.config.respect_robots_txt:
            return True
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base in self._robots:
            parser = self._robots[base]
            return True if parser is None else parser.can_fetch(self.config.user_agent, url)

        robots_url = f"{base}/robots.txt"
        parser = RobotFileParser()
        parser.set_url(robots_url)
        try:
            response = self._client.get(robots_url)
            if response.status_code in (401, 403):
                self._robots[base] = None
                logger.warning("robots.txt returned %s for %s; skipping source URL", response.status_code, base)
                return False
            if response.status_code >= 400:
                self._robots[base] = None
                return True
            parser.parse(response.text.splitlines())
            self._robots[base] = parser
            allowed = parser.can_fetch(self.config.user_agent, url)
            if not allowed:
                self.stats["robots_blocked"] += 1
                logger.info("robots.txt disallows %s", url)
            return allowed
        except httpx.HTTPError as exc:
            logger.warning("Could not read robots.txt for %s (%s); allowing public page", base, exc)
            self._robots[base] = None
            return True

    def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        use_cache: bool = True,
        cache_ttl_seconds: int | None = None,
    ) -> HttpResponse:
        if check_robots and not self.robots_allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")

        cache_key = f"{method}:{url}:{json.dumps(params or {}, sort_keys=True)}:{json.dumps(json_body or {}, sort_keys=True)}"
        if use_cache and method == "GET":
            cached = self._read_cache(cache_key)
            if cached is not None:
                self.stats["cache_hits"] += 1
                return cached

        attempts = max(1, self.config.max_retries + 1)
        last_exc: Exception | None = None
        for attempt in range(attempts):
            self._respect_rate_limit(url)
            self.stats["requests"] += 1
            try:
                response = self._client.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
                if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
                    self.stats["retries"] += 1
                    retry_after = response.headers.get("Retry-After")
                    delay = self.config.backoff_seconds * (2**attempt)
                    if retry_after:
                        try:
                            delay = max(delay, float(retry_after))
                        except ValueError:
                            pass
                    logger.warning(
                        "HTTP %s from %s; retrying in %.1fs", response.status_code, url, delay
                    )
                    time.sleep(min(delay, 30))
                    continue

                result = HttpResponse(
                    url=str(response.url),
                    status_code=response.status_code,
                    content=response.content,
                    headers=dict(response.headers),
                )
                if response.status_code < 400 and method == "GET":
                    self._write_cache(cache_key, result)
                return result
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                self.stats["errors"] += 1
                if attempt < attempts - 1:
                    delay = self.config.backoff_seconds * (2**attempt)
                    logger.warning("Request failed for %s (%s); retrying in %.1fs", url, exc, delay)
                    self.stats["retries"] += 1
                    time.sleep(delay)
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError(f"Request failed unexpectedly: {url}")

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        use_cache: bool = True,
        cache_ttl_seconds: int | None = None,
    ) -> HttpResponse:
        return self._request(
            "GET",
            url,
            params=params,
            headers=headers,
            check_robots=check_robots,
            use_cache=use_cache,
            cache_ttl_seconds=cache_ttl_seconds,
        )

    def post(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
    ) -> HttpResponse:
        return self._request(
            "POST",
            url,
            json_body=json_body,
            headers=headers,
            check_robots=check_robots,
            use_cache=False,
        )
