from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import SeniorityConfig


@dataclass(frozen=True)
class SeniorityDecision:
    allowed: bool
    score: float
    reason: str
    years_required: int | None = None


YEAR_PATTERNS = [
    # "5+ years", "5 years", "3-5 years", "at least 5 years of experience"
    re.compile(
        r"(?:(?:at\s+least|minimum|min\.?)\s+)?(\d{1,2})\s*\+?\s*"
        r"(?:(?:-|to|–)\s*(\d{1,2}))?\s*(?:years?|yrs?)\b",
        re.IGNORECASE,
    ),
    # Dutch: "5 jaar ervaring", "minimaal 5 jaar", "3 tot 5 jaar"
    re.compile(
        r"(?:(?:minimaal|min\.?|ten\s+minste)\s+)?(\d{1,2})\s*\+?\s*"
        r"(?:(?:-|tot|en|–)\s*(\d{1,2}))?\s*(?:jaar|jaren)\b",
        re.IGNORECASE,
    ),
]


def _title_has_term(title: str, terms: list[str]) -> str | None:
    normalized = re.sub(r"\s+", " ", title.lower())
    for term in terms:
        term_normalized = term.lower().strip()
        if not term_normalized:
            continue
        if term_normalized.endswith("."):
            if re.search(rf"(?<!\w){re.escape(term_normalized)}", normalized):
                return term
        elif re.search(rf"(?<!\w){re.escape(term_normalized)}(?!\w)", normalized):
            return term
    return None


def extract_years_required(description: str, extra_patterns: list[str] | None = None) -> int | None:
    text = re.sub(r"\s+", " ", description or "")
    matches: list[int] = []
    for pattern in YEAR_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            context = text[max(0, start - 80) : min(len(text), end + 80)].lower()
            if not any(
                marker in context
                for marker in (
                    "experience",
                    "ervaring",
                    "werkervaring",
                    "years",
                    "jaar",
                    "minimaal",
                    "minimum",
                    "at least",
                )
            ):
                continue
            try:
                matches.append(int(match.group(1)))
            except (TypeError, ValueError):
                continue
    for pattern in extra_patterns or []:
        try:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                matches.append(int(match.group(1)))
        except (re.error, IndexError, ValueError):
            continue
    return min(matches) if matches else None


def evaluate_seniority(
    title: str, description: str, config: SeniorityConfig
) -> SeniorityDecision:
    rejected_term = _title_has_term(title, config.reject_title_terms)
    if rejected_term:
        return SeniorityDecision(
            allowed=False,
            score=0,
            reason=f"Seniority term in title: {rejected_term}",
        )

    years = extract_years_required(description, config.max_years_patterns)
    if years is not None and years > config.max_years:
        return SeniorityDecision(
            allowed=False,
            score=0,
            reason=f"Requires {years}+ years (maximum is {config.max_years})",
            years_required=years,
        )

    lowered = title.lower()
    if re.search(r"\b(junior|jr\.?|entry[- ]level|graduate|trainee|internship|werkstudent)\b", lowered):
        return SeniorityDecision(True, 100, "Explicitly junior/graduate/trainee", years)
    if re.search(r"\b(medior|mid[- ]level|intermediate)\b", lowered):
        return SeniorityDecision(True, 80, "Medior/mid-level role", years)
    if years is not None and years <= 4:
        return SeniorityDecision(True, 80, f"Requires only {years} year(s)", years)
    return SeniorityDecision(True, 65, "No seniority term in title", years)
