from __future__ import annotations

from urllib.parse import quote_plus

from .scrapers import GenericJsonLdScraper


class DutchStartupJobsSource(GenericJsonLdScraper):
    name = "dutchstartupjobs"
    search_base = "https://dutchstartupjobs.com/jobs"
    link_pattern = r"dutchstartupjobs\.com/(?:jobs|companies)/"
    max_results_per_query = 5

    def search_url(self, query: str) -> str:
        return f"{self.search_base}?search={quote_plus(query)}"
