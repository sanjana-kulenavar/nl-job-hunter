from __future__ import annotations

from urllib.parse import quote_plus

from .scrapers import GenericJsonLdScraper


class JobbirdSource(GenericJsonLdScraper):
    name = "jobbird"
    search_base = "https://www.jobbird.com/nl/vacature"
    link_pattern = r"jobbird\.com/nl/vacature/\d+"
    max_results_per_query = 6

    def search_url(self, query: str) -> str:
        return f"{self.search_base}?s={quote_plus(query)}&rad=30&ot=date"
