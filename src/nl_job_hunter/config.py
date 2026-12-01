from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class AppSection(StrictModel):
    timezone: str = "Europe/Amsterdam"
    database: str = "data/jobhunter.db"
    cache_dir: str = ".cache/http"
    reports_dir: str = "reports"
    log_level: str = "INFO"
    log_file: str | None = "data/jobhunter.log"


class SalaryConfig(StrictModel):
    minimum_gross_annual: int | None = None
    currency: str = "EUR"


class ProfileConfig(StrictModel):
    name: str = "Candidate"
    needs_sponsorship: bool = False
    max_years_experience: int = 4
    salary: SalaryConfig = Field(default_factory=SalaryConfig)
    skills: list[str] = Field(default_factory=list)


class LocationsConfig(StrictModel):
    country: str = "Netherlands"
    primary: list[str] = Field(default_factory=list)
    commutable: list[str] = Field(default_factory=list)
    lower: list[str] = Field(default_factory=list)
    allow_hybrid: bool = True
    allow_remote_nl_employer: bool = True
    reject_other_cities: bool = True
    known_nl_employers: list[str] = Field(default_factory=list)


class RoleCategory(StrictModel):
    label: str
    priority: int = 50
    title_keywords: list[str] = Field(default_factory=list)
    description_keywords: list[str] = Field(default_factory=list)


class SearchConfig(StrictModel):
    max_age_days: int = 7
    queries: list[str] = Field(default_factory=list)
    role_categories: dict[str, RoleCategory] = Field(default_factory=dict)

    @property
    def ordered_categories(self) -> list[tuple[str, RoleCategory]]:
        return sorted(
            self.role_categories.items(), key=lambda item: item[1].priority, reverse=True
        )


class LLMConfig(StrictModel):
    enabled: bool = False
    provider: str = "openai-compatible"
    model: str = "gpt-4o-mini"
    api_key_env: str = "OPENAI_API_KEY"
    base_url: str = "https://api.openai.com/v1"
    max_calls_per_run: int = 20
    timeout_seconds: int = 20


class LanguageConfig(StrictModel):
    strict_categories: list[str] = Field(default_factory=lambda: ["data_entry"])
    extra_dutch_required_patterns: list[str] = Field(default_factory=list)
    extra_dutch_plus_patterns: list[str] = Field(default_factory=list)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    min_description_chars_for_language_detection: int = 80


class SeniorityConfig(StrictModel):
    reject_title_terms: list[str] = Field(default_factory=list)
    max_years: int = 4
    max_years_patterns: list[str] = Field(default_factory=list)


class FiltersConfig(StrictModel):
    agencies: list[str] = Field(default_factory=list)
    evergreen_patterns: list[str] = Field(default_factory=list)
    exclude_title_terms: list[str] = Field(default_factory=list)
    reject_unknown_role_categories: bool = True


class ScoringWeights(StrictModel):
    role: float = 30
    skills: float = 20
    seniority: float = 12
    location: float = 15
    freshness: float = 10
    salary: float = 5
    language_environment: float = 4
    sponsorship: float = 4


class LocationScores(StrictModel):
    primary: float = 100
    commutable: float = 80
    lower: float = 55
    elsewhere_in_country: float = 30
    remote_nl: float = 50


class ScoringConfig(StrictModel):
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    location_scores: LocationScores = Field(default_factory=LocationScores)
    role_scores: dict[str, float] = Field(default_factory=dict)
    english_environment_patterns: list[str] = Field(default_factory=list)
    freshness_half_life_days: int = 7


class SponsorshipConfig(StrictModel):
    recognised_sponsors: list[str] = Field(default_factory=list)


class DedupeConfig(StrictModel):
    fuzzy_company_threshold: int = 90
    fuzzy_title_threshold: int = 90


class ReportConfig(StrictModel):
    top_n: int = 30
    min_score: float = 20
    title: str = "Daily no-Dutch job shortlist"
    min_strong_jobs: int = 10


class EmailConfig(StrictModel):
    enabled: bool = False
    subject_prefix: str = "[Job Hunter]"


class TelegramConfig(StrictModel):
    enabled: bool = False
    disable_web_page_preview: bool = True


class NotificationsConfig(StrictModel):
    email: EmailConfig = Field(default_factory=EmailConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)


class HttpConfig(StrictModel):
    user_agent: str = "nl-job-hunter/0.1 (+personal job-search bot)"
    timeout_seconds: int = 30
    max_retries: int = 3
    backoff_seconds: float = 1.5
    rate_limit_seconds: float = 1.0
    cache_ttl_seconds: int = 21600
    respect_robots_txt: bool = True


class ATSConfig(StrictModel):
    enabled: bool = True
    companies_file: str = "companies.yaml"
    max_companies: int = 0
    max_per_company: int = 100


class SpreadsheetConfig(StrictModel):
    enabled: bool = False
    provider: str = "google_sheets"
    spreadsheet_id: str = ""
    spreadsheet_id_env: str = "GOOGLE_SHEET_ID"
    worksheet: str = "Jobs"
    service_account_json_env: str = "GOOGLE_SERVICE_ACCOUNT_JSON"
    service_account_file_env: str = "GOOGLE_APPLICATION_CREDENTIALS"
    service_account_file: str = ""
    sync_existing: bool = True


class GeneralLLMConfig(StrictModel):
    request_timeout_seconds: int = 25


class AppConfig(StrictModel):
    app: AppSection = Field(default_factory=AppSection)
    profile: ProfileConfig = Field(default_factory=ProfileConfig)
    locations: LocationsConfig = Field(default_factory=LocationsConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    role_categories: dict[str, RoleCategory] = Field(default_factory=dict)
    language: LanguageConfig = Field(default_factory=LanguageConfig)
    seniority: SeniorityConfig = Field(default_factory=SeniorityConfig)
    filters: FiltersConfig = Field(default_factory=FiltersConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    sponsorship: SponsorshipConfig = Field(default_factory=SponsorshipConfig)
    dedupe: DedupeConfig = Field(default_factory=DedupeConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)
    http: HttpConfig = Field(default_factory=HttpConfig)
    ats: ATSConfig = Field(default_factory=ATSConfig)
    spreadsheet: SpreadsheetConfig = Field(default_factory=SpreadsheetConfig)
    llm: GeneralLLMConfig = Field(default_factory=GeneralLLMConfig)
    sources: dict[str, dict[str, Any]] = Field(default_factory=dict)

    # Runtime-only location of config.yaml. Excluded from serialization.
    root_dir: Path = Field(default=Path("."), exclude=True)

    @field_validator("role_categories", mode="before")
    @classmethod
    def _merge_roles(cls, value: Any) -> Any:
        return value or {}

    def enrich(self) -> AppConfig:
        """Allow role categories at top-level and under search; validate basics."""
        if not self.search.role_categories and self.role_categories:
            self.search.role_categories = self.role_categories
        elif self.role_categories:
            for key, role in self.role_categories.items():
                self.search.role_categories.setdefault(key, role)
        return self

    def resolve_path(self, value: str | Path) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.root_dir / path
        return path

    @property
    def database_path(self) -> Path:
        return self.resolve_path(self.app.database)

    @property
    def cache_path(self) -> Path:
        return self.resolve_path(self.app.cache_dir)

    @property
    def reports_path(self) -> Path:
        return self.resolve_path(self.app.reports_dir)

    @property
    def log_path(self) -> Path | None:
        return self.resolve_path(self.app.log_file) if self.app.log_file else None

    def source_enabled(self, name: str) -> bool:
        if name == "ats":
            return self.ats.enabled
        settings = self.sources.get(name, {})
        return bool(settings.get("enabled", False))


def find_project_root(start: Path | None = None) -> Path:
    env_root = os.getenv("NL_JOB_HUNTER_HOME")
    if env_root:
        return Path(env_root).expanduser().resolve()
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "config.yaml").is_file() and (candidate / "pyproject.toml").is_file():
            return candidate
    # Also support running from an installed package while cwd is the project.
    if (current / "config.yaml").is_file():
        return current
    return current


def load_config(path: str | Path | None = None) -> AppConfig:
    if path is None:
        root = find_project_root()
        config_path = root / "config.yaml"
    else:
        config_path = Path(path).expanduser().resolve()
        root = config_path.parent

    if not config_path.is_file():
        raise FileNotFoundError(
            f"Config file not found: {config_path}. Run from the project root or set "
            "NL_JOB_HUNTER_HOME."
        )

    load_dotenv(root / ".env", override=False)
    with config_path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    config = AppConfig.model_validate(raw)
    config.root_dir = root
    config.enrich()
    return config


def load_companies(path: str | Path, enabled_only: bool = True) -> list[dict[str, Any]]:
    """Load ATS company entries from companies.yaml.

    Entries are intentionally plain dicts so users can add platform-specific
    fields without changing Python code.
    """
    company_path = Path(path)
    if not company_path.is_file():
        return []
    with company_path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    companies = raw.get("companies", raw if isinstance(raw, list) else [])
    if not isinstance(companies, list):
        raise ValueError("companies.yaml must contain a list under 'companies'")
    result: list[dict[str, Any]] = []
    for entry in companies:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        if enabled_only and not entry.get("enabled", True):
            continue
        result.append(entry)
    return result
