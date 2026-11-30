from __future__ import annotations

import re

from ..config import FiltersConfig


def excluded_title_reason(title: str, config: FiltersConfig | None = None) -> str | None:
    if config is None:
        return None
    title_lower = (title or "").lower()
    for term in config.exclude_title_terms:
        if re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", title_lower):
            return f"Excluded adjacent/irrelevant title term: {term}"
    return None


def is_evergreen_or_fake_posting(
    title: str, company: str, description: str, config: FiltersConfig
) -> str | None:
    """Return a rejection reason for talent-pool / evergreen agency postings."""
    title_lower = title.lower()
    description_lower = description.lower()
    patterns = list(config.evergreen_patterns) + ["evergreen", "talent pool", "talentenpool"]

    for pattern in patterns:
        normalized = pattern.lower()
        if re.search(rf"(?<!\w){re.escape(normalized)}(?!\w)", title_lower):
            return f"Evergreen/talent-pool title: {pattern}"

    company_lower = company.lower()
    is_agency = any(
        agency.lower() in company_lower or company_lower in agency.lower()
        for agency in config.agencies
        if agency
    )
    if is_agency:
        for pattern in patterns:
            if re.search(rf"(?<!\w){re.escape(pattern.lower())}(?!\w)", description_lower):
                return f"Agency evergreen/talent-pool posting: {pattern}"
    # Generic agency titles with no actual role.
    generic_titles = {
        "data analyst",
        "data engineer",
        "oracle developer",
        "júnior data analyst",
        "junior data analyst",
        "open application",
        "open sollicitatie",
    }
    if is_agency and title_lower.strip() in generic_titles and len(description) < 250:
        return "Agency posting with no concrete role details"
    return None
