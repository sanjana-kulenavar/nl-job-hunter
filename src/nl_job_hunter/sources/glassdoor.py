from __future__ import annotations

from .blocked import BlockedPolicySource


class GlassdoorSource(BlockedPolicySource):
    name = "glassdoor"
    reason = "Glassdoor blocks automated access with anti-bot controls. Disabled by policy."
