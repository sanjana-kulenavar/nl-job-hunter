from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import LocationsConfig, ScoringConfig


@dataclass(frozen=True)
class LocationMatch:
    allowed: bool
    tier: str
    city: str
    score: float
    remote: bool
    reason: str


FOREIGN_COUNTRY_CUES = [
    "germany",
    "deutschland",
    "belgium",
    "belgië",
    "belgie",
    "france",
    "frankrijk",
    "united kingdom",
    "uk",
    "england",
    "london",
    "ireland",
    "spain",
    "spanje",
    "portugal",
    "italy",
    "poland",
    "polska",
    "romania",
    "sweden",
    "denmark",
    "norway",
    "finland",
    "switzerland",
    "austria",
    "united states",
    "usa",
    "u.s.",
    "canada",
    "brazil",
    "india",
    "pakistan",
    "australia",
    "singapore",
    "united arab emirates",
    "dubai",
    "south africa",
    "europe",
    "emea",
    "worldwide",
    "anywhere",
]

NL_COUNTRY_PATTERNS = [
    r"\bnetherlands\b",
    r"\bnederland\b",
    r"\bthe hague\b",
    r"\bden haag\b",
    r"\b'n?gravenhage\b",
    r"\bnl\b",
]

CITY_ALIASES = {
    "the hague": "The Hague",
    "den haag": "The Hague",
    "'s-gravenhage": "The Hague",
    "s-gravenhage": "The Hague",
    "amsterdam": "Amsterdam",
    "utrecht": "Utrecht",
    "amersfoort": "Amersfoort",
    "hilversum": "Hilversum",
    "amstelveen": "Amstelveen",
    "houten": "Houten",
    "nieuwegein": "Nieuwegein",
    "almere": "Almere",
    "schiphol": "Schiphol",
    "schiphol-rijk": "Schiphol",
    "schiphol airport": "Schiphol",
    "zeist": "Zeist",
    "haarlem": "Haarlem",
    "leiden": "Leiden",
    "delft": "Delft",
    "breda": "Breda",
    "rotterdam": "Rotterdam",
    "hoofddorp": "Hoofddorp",
    "diemen": "Diemen",
    "maarssen": "Maarssen",
    "woerden": "Woerden",
}


def _contains_word(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE))


def _city_match(text: str, cities: list[str]) -> str | None:
    for city in sorted(cities, key=len, reverse=True):
        normalized = city.lower()
        if _contains_word(text, normalized):
            return CITY_ALIASES.get(normalized, city)
    # Aliases for common variants (Den Haag / The Hague etc.)
    for alias, canonical in CITY_ALIASES.items():
        if canonical in cities and _contains_word(text, alias):
            return canonical
    return None


def _is_known_nl_employer(company: str, known: list[str]) -> bool:
    normalized_company = re.sub(r"[^a-z0-9 ]+", " ", company.lower())
    for employer in known:
        normalized = re.sub(r"[^a-z0-9 ]+", " ", employer.lower()).strip()
        if normalized and normalized in normalized_company:
            return True
    return False


def _remote_requested(location: str, remote: bool | None) -> bool:
    if remote:
        return True
    lowered = location.lower()
    return bool(re.search(r"\b(remote|fully remote|remote-only|thuiswerk)\b", lowered))


def evaluate_location(
    location: str,
    *,
    title: str = "",
    company: str = "",
    remote: bool | None = False,
    company_country: str | None = None,
    config: LocationsConfig,
    scoring: ScoringConfig,
) -> LocationMatch:
    text = f"{location} {title}".strip()
    lowered = text.lower()
    is_remote = _remote_requested(location, remote)
    is_known_nl = _is_known_nl_employer(company, config.known_nl_employers)
    if company_country and company_country.lower() in {"nl", "netherlands", "nederland"}:
        is_known_nl = True

    primary_city = _city_match(text, config.primary)
    commutable_city = _city_match(text, config.commutable)
    lower_city = _city_match(text, config.lower)
    any_allowed_city = primary_city or commutable_city or lower_city
    nl_country = any(re.search(pattern, lowered) for pattern in NL_COUNTRY_PATTERNS)
    foreign = next(
        (cue for cue in FOREIGN_COUNTRY_CUES if _contains_word(lowered, cue)),
        None,
    )
    generic_remote = {"europe", "emea", "worldwide", "anywhere"}

    # Explicit foreign country wins over a same-named city (e.g. Amsterdam, USA),
    # except for generic "remote Europe" postings from a known Dutch employer.
    if foreign and not nl_country and foreign not in generic_remote:
        return LocationMatch(
            False, "outside", "", 0, is_remote, f"Outside the Netherlands ({foreign})"
        )
    if foreign and not nl_country and not any_allowed_city and not (
        is_remote and is_known_nl
    ):
        return LocationMatch(
            False, "outside", "", 0, is_remote, f"Outside the Netherlands ({foreign})"
        )

    if primary_city:
        tier = "primary"
        label = "Utrecht/Amsterdam (primary)"
        city = primary_city
    elif commutable_city:
        tier = "commutable"
        label = "commutable area"
        city = commutable_city
    elif lower_city:
        tier = "lower"
        label = "lower-priority Dutch city"
        city = lower_city
    elif is_remote and is_known_nl and config.allow_remote_nl_employer:
        tier = "remote_nl"
        label = "remote with an NL-based employer"
        city = ""
    elif is_remote and not is_known_nl:
        return LocationMatch(
            False,
            "outside",
            "",
            0,
            True,
            "Remote role, but employer is not verifiably NL-based",
        )
    elif nl_country:
        if config.reject_other_cities:
            return LocationMatch(
                False,
                "outside",
                "",
                0,
                is_remote,
                "Dutch location outside the configured Utrecht/Amsterdam area",
            )
        tier = "elsewhere_in_country"
        label = "elsewhere in the Netherlands"
        city = ""
    elif is_remote and is_known_nl:
        tier = "remote_nl"
        label = "remote with an NL-based employer"
        city = ""
    else:
        return LocationMatch(
            False,
            "outside",
            "",
            0,
            is_remote,
            f"Location not recognized as allowed NL area: {location or 'unknown'}",
        )

    score = getattr(scoring.location_scores, tier, 0)
    reason = f"Location: {label}" + (f" ({city})" if city else "")
    return LocationMatch(True, tier, city, score, is_remote, reason)
