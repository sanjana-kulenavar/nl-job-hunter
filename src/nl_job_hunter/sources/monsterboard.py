from __future__ import annotations

from urllib.parse import quote_plus

from .scrapers import GenericJsonLdScraper


class MonsterboardSource(GenericJsonLdScraper):
    name = "monsterboard"
    search_base = "https://www.monsterboard.nl/vacatures/zoeken/"
    link_pattern = r"monsterboard\.nl/vacature|monster\.com"
    max_results_per_query = 5

    def search_url(self, query: str) -> str:
        return f"{self.search_base}?q={quote_plus(query)}&where=Utrecht"
