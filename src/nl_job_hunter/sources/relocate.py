from __future__ import annotations

from .blocked import BlockedPolicySource


class RelocateSource(BlockedPolicySource):
    name = "relocate"
    reason = (
        "Relocate.me search is partly client-rendered; no stable public feed. "
        "Disabled by default."
    )
