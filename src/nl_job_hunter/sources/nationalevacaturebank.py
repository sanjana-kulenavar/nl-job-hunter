from __future__ import annotations

from urllib.parse import quote_plus

from .scrapers import GenericJsonLdScraper


class NationaleVacaturebankSource(GenericJsonLdScraper):
    name = "nationalevacaturebank"
    search_base = "https://www.nationalevacaturebank.nl/vacature/zoeken"
    link_pattern = r"nationalevacaturebank\.nl/vacature/[^/?#]+"
    max_results_per_query = 5

    def search_url(self, query: str) -> str:
        # robots.txt disallows /vacature/zoeken?* for generic bots, so the HTTP
        # client will refuse this before any page is fetched. Kept as a plugin so
        # the policy decision is visible in the daily log.
        return f"{self.search_base}?query={quote_plus(query)}&location=Utrecht"
