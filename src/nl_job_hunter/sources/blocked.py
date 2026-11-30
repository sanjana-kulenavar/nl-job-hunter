from __future__ import annotations

from .base import JobSource, SourceContext, SourceSkipped


class BlockedPolicySource(JobSource):
    reason = "Source blocks automated access; skipped by policy."

    def fetch(self, context: SourceContext) -> list:  # type: ignore[override]
        raise SourceSkipped(self.reason)
