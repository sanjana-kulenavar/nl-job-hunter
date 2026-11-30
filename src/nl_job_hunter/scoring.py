from __future__ import annotations

import re
from datetime import date

from .config import AppConfig, RoleCategory
from .filters.location import LocationMatch, evaluate_location
from .filters.seniority import SeniorityDecision, evaluate_seniority
from .models import NormalizedJob, ScoreResult


def _keyword_present(keyword: str, text: str) -> bool:
    keyword = keyword.strip().lower()
    if not keyword:
        return False
    return bool(
        re.search(
            rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])",
            text.lower(),
        )
    )


# A traineeship only belongs in the shortlist when its discipline is data,
# BI, Oracle or IT. Generic operations/marketing/robotics internships are not
# target roles even though their title contains "internship" or "trainee".
TRAINEE_TITLE_TERMS = [
    "data",
    "analytics",
    "analyst",
    "business intelligence",
    "bi",
    "sql",
    "database",
    "etl",
    "oracle",
    "data warehouse",
    "reporting",
    "master data",
    "machine learning",
    "artificial intelligence",
]

TRAINEE_DESCRIPTION_TERMS = [
    "data analyst",
    "data engineer",
    "data science",
    "data analytics",
    "business intelligence",
    "analytics engineer",
    "reporting analyst",
    "bi analyst",
    "data warehouse",
    "data pipeline",
    "data entry",
    "master data",
    "power bi",
    "tableau",
    "sql",
    "etl",
    "oracle",
]


def _is_data_it_traineeship(title: str, description: str = "") -> bool:
    if re.search(r"(?<!\w)it(?!\w)", title, re.IGNORECASE):
        return True
    if any(_keyword_present(term, title) for term in TRAINEE_TITLE_TERMS):
        return True
    return any(_keyword_present(term, description) for term in TRAINEE_DESCRIPTION_TERMS)


def detect_category(
    title: str, description: str, config: AppConfig
) -> tuple[str | None, RoleCategory | None]:
    title_text = title or ""
    description_text = description or ""

    # A traineeship remains a traineeship even if the title also names the
    # discipline, unless an Oracle Retail specialism is explicit.
    oracle_role = config.search.role_categories.get("oracle")
    oracle_in_title = bool(
        oracle_role
        and any(_keyword_present(keyword, title_text) for keyword in oracle_role.title_keywords)
    )
    trainee_role = config.search.role_categories.get("traineeship")
    if not oracle_in_title and trainee_role:
        trainee_title = any(
            _keyword_present(keyword, title_text) for keyword in trainee_role.title_keywords
        )
        if trainee_title and _is_data_it_traineeship(title_text, description_text):
            return "traineeship", trainee_role

    for key, role in config.search.ordered_categories:
        if any(_keyword_present(keyword, title_text) for keyword in role.title_keywords):
            if key == "traineeship" and not _is_data_it_traineeship(
                title_text, description_text
            ):
                continue
            return key, role

    # Oracle Retail is often advertised as a generic "Consultant" or "Analyst";
    # description evidence is strong enough for this specialist category.
    if oracle_role and any(
        _keyword_present(keyword, description_text) for keyword in oracle_role.description_keywords
    ):
        return "oracle", oracle_role
    return None, None


def _skill_score(description: str, title: str, skills: list[str]) -> tuple[float, list[str]]:
    text = f"{title}\n{description}".lower()
    matched: list[str] = []
    for skill in skills:
        if _keyword_present(skill, text):
            matched.append(skill)
    if not matched:
        return 15.0, []
    score = min(100.0, 25.0 + len(matched) * 11.0)
    return score, matched


def _freshness_score(
    posted_at: date | None, today: date, half_life_days: int
) -> tuple[float, str]:
    if posted_at is None:
        return 55.0, "Posting date not listed"
    age = max(0, (today - posted_at).days)
    if age == 0:
        return 100.0, "Posted today"
    if age == 1:
        return 92.0, "Posted yesterday"
    window = max(1, half_life_days)
    score = max(0.0, 100.0 * (1 - age / (window + 1)))
    return score, f"Posted {age} days ago"


def parse_annual_salary(text: str) -> int | None:
    if not text:
        return None
    lowered = text.lower().replace("\u00a0", " ")
    amounts = re.findall(
        r"(?:€|eur|euro)?\s*(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(k)?",
        lowered,
    )
    candidates: list[float] = []
    for raw, k_suffix in amounts:
        if not raw:
            continue
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
            cleaned = raw.replace(".", "").replace(",", "")
        else:
            cleaned = raw.replace(",", ".")
        try:
            value = float(cleaned)
        except ValueError:
            continue
        if k_suffix:
            value *= 1000
        if 100 <= value <= 1_000_000:
            candidates.append(value)
    if not candidates:
        return None
    value = max(candidates)
    if re.search(r"\b(?:per\s+(?:month|maand)|monthly|maandsalaris)\b", lowered):
        value *= 12
    elif re.search(r"\b(?:per\s+(?:week|week)|weekly)\b", lowered):
        value *= 52
    elif re.search(r"\b(?:per\s+(?:day|dag)|daily)\b", lowered):
        value *= 260
    elif re.search(r"\b(?:per\s+(?:hour|uur)|hourly|uursalaris)\b", lowered):
        value *= 2080
    return int(value)


def _salary_score(text: str, minimum: int | None) -> tuple[float, str]:
    annual = parse_annual_salary(text)
    if annual is None:
        return 50.0, "Salary not listed"
    if minimum is None:
        return 85.0, f"Salary listed (~€{annual:,}/year)"
    if annual >= minimum:
        return 100.0, f"Salary meets target (~€{annual:,}/year)"
    return 35.0, f"Salary below target (~€{annual:,}/year)"


def _english_bonus(description: str, title: str, patterns: list[str]) -> tuple[float, str]:
    text = f"{title}\n{description}".lower()
    for pattern in patterns:
        if pattern.lower() in text:
            return 100.0, f"English/international environment signal ('{pattern}')"
    return 0.0, ""


def _sponsorship_score(company: str, config: AppConfig) -> tuple[float, str]:
    if not config.profile.needs_sponsorship:
        return 0.0, ""
    company_lower = company.lower()
    for sponsor in config.sponsorship.recognised_sponsors:
        if sponsor.lower() in company_lower or company_lower in sponsor.lower():
            return 100.0, f"Recognised IND sponsor ({sponsor})"
    return 20.0, "Sponsorship status not recognised"


def score_job(
    job: NormalizedJob,
    config: AppConfig,
    *,
    today: date | None = None,
    location: LocationMatch | None = None,
    seniority: SeniorityDecision | None = None,
    language_is_plus: bool = False,
) -> ScoreResult:
    today = today or date.today()
    category, role = detect_category(job.title, job.description, config)
    if category is None or role is None:
        return ScoreResult(
            score=0,
            category="",
            reasons=["Not one of the target role categories"],
            components={},
        )

    location = location or evaluate_location(
        job.location,
        title=job.title,
        company=job.company,
        remote=job.remote,
        company_country=job.company_country,
        config=config.locations,
        scoring=config.scoring,
    )
    seniority = seniority or evaluate_seniority(job.title, job.description, config.seniority)

    role_score = config.scoring.role_scores.get(category, float(role.priority))
    skills_score, matched_skills = _skill_score(
        job.description, job.title, config.profile.skills
    )
    freshness_score, freshness_reason = _freshness_score(
        job.date_posted, today, config.scoring.freshness_half_life_days
    )
    # Only trust an explicit salary field. Scanning a whole description picks up
    # company revenue, funding rounds, years and other numbers as "salary".
    salary_score, salary_reason = _salary_score(
        job.salary_text, config.profile.salary.minimum_gross_annual
    )
    english_score, english_reason = _english_bonus(
        job.description, job.title, config.scoring.english_environment_patterns
    )
    sponsorship_score, sponsorship_reason = _sponsorship_score(job.company, config)

    weights = config.scoring.weights
    components: dict[str, float] = {
        "role": role_score,
        "skills": skills_score,
        "seniority": seniority.score,
        "location": location.score,
        "freshness": freshness_score,
        "salary": salary_score,
    }
    active_weights: dict[str, float] = {
        "role": weights.role,
        "skills": weights.skills,
        "seniority": weights.seniority,
        "location": weights.location,
        "freshness": weights.freshness,
        "salary": weights.salary,
    }
    if english_score > 0:
        components["language_environment"] = english_score
        active_weights["language_environment"] = weights.language_environment
    if config.profile.needs_sponsorship:
        components["sponsorship"] = sponsorship_score
        active_weights["sponsorship"] = weights.sponsorship

    total_weight = sum(active_weights.values()) or 1
    score = sum(components[key] * active_weights[key] for key in active_weights) / total_weight
    if language_is_plus:
        score -= 5
    score = round(max(0.0, min(100.0, score)), 1)

    reasons = [f"Role match: {role.label}"]
    if matched_skills:
        reasons.append("Skills: " + ", ".join(matched_skills[:8]))
    reasons.append(seniority.reason)
    reasons.append(location.reason)
    reasons.append(freshness_reason)
    if salary_reason and "not listed" not in salary_reason:
        reasons.append(salary_reason)
    if english_reason:
        reasons.append(english_reason)
    if sponsorship_reason:
        reasons.append(sponsorship_reason)
    if language_is_plus:
        reasons.append("Dutch is only a plus (score penalty applied)")

    return ScoreResult(
        score=score,
        category=category,
        reasons=reasons,
        components={key: round(value, 1) for key, value in components.items()},
    )
