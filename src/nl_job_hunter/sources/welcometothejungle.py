from __future__ import annotations

from .blocked import BlockedPolicySource


class WelcomeToTheJungleSource(BlockedPolicySource):
    name = "welcometothejungle"
    reason = (
        "Welcome to the Jungle/Otta uses a JS-gated public site. Disabled by default; "
        "enable only if you have an authorised feed."
    )
