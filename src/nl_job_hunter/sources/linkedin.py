from __future__ import annotations

from .blocked import BlockedPolicySource


class LinkedInSource(BlockedPolicySource):
    name = "linkedin"
    reason = (
        "LinkedIn's public job search blocks automated clients and its terms forbid "
        "scraping. Disabled by policy; use LinkedIn job alerts instead."
    )
