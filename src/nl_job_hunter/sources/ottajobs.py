from __future__ import annotations

from .blocked import BlockedPolicySource


class OttaSource(BlockedPolicySource):
    name = "ottajobs"
    reason = "Otta/Welcome to the Jungle is login- and JS-gated. Disabled by policy."
