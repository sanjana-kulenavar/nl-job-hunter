from __future__ import annotations

from .scrapers import GenericJsonLdScraper


class IamExpatSource(GenericJsonLdScraper):
    name = "iamexpat"
    search_base = "https://www.iamexpat.nl/career/jobs-netherlands"
    link_pattern = r"iamexpat\.nl/career/jobs-netherlands/"
    use_search_query = False
    max_results_per_query = 8
