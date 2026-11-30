from __future__ import annotations

from .blocked import BlockedPolicySource


class RecruiterPagesSource(BlockedPolicySource):
    name = "recruiter_pages"
    reason = (
        "Large recruiter portals (Randstad, Adecco, Hays, Michael Page, etc.) use "
        "anti-bot gates. They are covered through APIs, ATS feeds and query sources; "
        "direct portal scraping is disabled by policy."
    )
