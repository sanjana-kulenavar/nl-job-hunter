from __future__ import annotations

from urllib.parse import quote_plus

from .scrapers import GenericJsonLdScraper


class WerkzoekenSource(GenericJsonLdScraper):
    name = "werkzoeken"
    search_base = "https://www.werkzoeken.nl/vacatures/"
    link_pattern = r"werkzoeken\.nl/vacature/"
    max_results_per_query = 5

    def search_url(self, query: str) -> str:
        return f"https://www.werkzoeken.nl/vacatures/?q={quote_plus(query)}"
