from __future__ import annotations

from .blocked import BlockedPolicySource


class IndeedSource(BlockedPolicySource):
    name = "indeed"
    reason = (
        "Indeed blocks automated search (captcha/anti-bot). Disabled by policy; "
        "use Indeed alerts or an authorised API instead."
    )
