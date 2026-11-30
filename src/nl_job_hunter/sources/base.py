from __future__ import annotations

import abc
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..config import AppConfig
from ..http import CachedHttpClient
from ..models import RawJob


class SourceSkipped(Exception):
    """Source is unavailable because of missing credentials or a policy block."""


class SourceBlocked(SourceSkipped):
    """The source blocks automated access; we stop instead of bypassing it."""


@dataclass
class SourceContext:
    config: AppConfig
    http: CachedHttpClient
    logger: logging.Logger
    today: date
    stats: dict[str, Any] = field(default_factory=dict)

    def settings(self, source: str) -> dict[str, Any]:
        return dict(self.config.sources.get(source, {}))

    def queries(self, limit: int | None = None) -> list[str]:
        queries = list(self.config.search.queries)
        return queries[:limit] if limit else queries


class JobSource(abc.ABC):
    name: str = "base"
    check_robots: bool = False
    api: bool = False

    @abc.abstractmethod
    def fetch(self, context: SourceContext) -> list[RawJob]:
        raise NotImplementedError

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name}>"


def probable_netherlands(location: str) -> bool:
    location_lower = (location or "").lower()
    if any(
        cue in location_lower
        for cue in (
            "netherlands",
            "nederland",
            "utrecht",
            "amsterdam",
            "amersfoort",
            "hilversum",
            "amstelveen",
            "houten",
            "nieuwegein",
            "almere",
            "schiphol",
            "zeist",
            "haarlem",
            "leiden",
            "delft",
            "breda",
            "rotterdam",
            "den haag",
            "the hague",
        )
    ):
        return True
    return False
