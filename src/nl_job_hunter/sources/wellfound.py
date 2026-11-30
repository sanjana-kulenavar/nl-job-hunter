from __future__ import annotations

from .blocked import BlockedPolicySource


class WellfoundSource(BlockedPolicySource):
    name = "wellfound"
    reason = "Wellfound blocks automated access. Disabled by policy."
