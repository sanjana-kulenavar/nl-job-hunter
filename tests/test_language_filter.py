from __future__ import annotations

import pytest

from nl_job_hunter.config import LanguageConfig
from nl_job_hunter.filters.language import classify_language

REJECT_PHRASES = [
    "Fluent Dutch is required for this role.",
    "You must speak Dutch.",
    "Dutch is mandatory.",
    "This is a Dutch-speaking team.",
    "Native Dutch speaker needed.",
    "Dutch language skills are required.",
    "Excellent command of Dutch.",
    "We require Dutch and English fluency.",
    "Working proficiency in Dutch.",
    "Conversational Dutch required.",
    "Dutch mother tongue.",
    "Bilingual Dutch/English.",
    "Dutch is a must.",
    "Wij zoeken een vloeiend Nederlands sprekende collega.",
    "Nederlands is vereist.",
    "De Nederlandse taal is vereist.",
    "Uitstekende beheersing van de Nederlandse taal.",
    "Je spreekt vloeiend Nederlands.",
    "Nederlandstalige kandidaat gezocht.",
    "Moedertaal Nederlands.",
    "Nederlands is een must.",
    "Goede beheersing van de Nederlandse taal is nodig.",
    "Nederlands en Engels vloeiend.",
    "Zowel Nederlands als Engels.",
    "Nederlands op moedertaalniveau.",
    "De voertaal is Nederlands.",
    "Werktaal Nederlands.",
    "Nederlands is verplicht.",
    "Nederlands spreken is noodzakelijk.",
    "Wij verwachten een Nederlandssprekende medewerker.",
]

ACCEPT_PHRASES = [
    "Dutch is not required.",
    "No Dutch needed.",
    "No Dutch language required.",
    "You do not need to speak Dutch.",
    "You don't need to speak Dutch.",
    "English is enough; no Dutch.",
    "English-only team.",
    "Dutch is a plus.",
    "Dutch is nice to have.",
    "Knowledge of Dutch is a plus.",
    "Dutch preferred.",
    "Dutch speaking is a plus.",
    "Nederlands is een pluspunt.",
    "Nederlands is niet vereist.",
    "Geen Nederlands nodig.",
    "Nederlands is een pré.",
    "Nederlands is wenselijk.",
    "Nederlands niet verplicht.",
    "Nederlands is niet nodig.",
    "Engels is voldoende.",
]


@pytest.mark.parametrize("phrase", REJECT_PHRASES)
def test_explicit_dutch_requirement_rejected(phrase: str) -> None:
    decision = classify_language("Data Analyst", phrase, LanguageConfig())
    assert decision.dutch_required is True, decision.reason


@pytest.mark.parametrize("phrase", ACCEPT_PHRASES)
def test_negated_or_plus_dutch_not_hard_rejected(phrase: str) -> None:
    decision = classify_language("Data Analyst", phrase, LanguageConfig())
    assert decision.dutch_required is False, decision.reason


def test_plus_is_flagged_for_lower_score() -> None:
    decision = classify_language("Data Analyst", "Dutch is a plus.", LanguageConfig())
    assert decision.dutch_required is False
    assert decision.is_plus is True


def test_long_english_description_accepted() -> None:
    description = (
        "We are looking for a data analyst to join our international team in Amsterdam. "
        "You will build SQL reports, maintain Power BI dashboards, and work with stakeholders "
        "across Europe. We offer a hybrid working environment and an English-speaking team. "
        "The ideal candidate has two years of experience with SQL and Excel. "
        "You will support the finance and operations departments with reporting and analysis."
    )
    decision = classify_language("Data Analyst", description, LanguageConfig())
    assert decision.dutch_required is False, decision.reason


def test_long_dutch_description_rejected_even_without_keywords() -> None:
    description = (
        "Wij zijn op zoek naar een data analist voor ons team in Utrecht. Je gaat rapportages "
        "maken, queries schrijven en dashboards onderhouden voor verschillende afdelingen. "
        "Je hebt ervaring met SQL en Excel en je werkt graag samen met collega's. "
        "Wij bieden een hybride werkomgeving, een goed salaris en ruime opleidingsmogelijkheden. "
        "Herken jij jezelf in deze functie en wil je deel uitmaken van ons team? "
        "Solliciteer dan direct via de website en vertel ons waarom jij de juiste kandidaat bent."
    )
    decision = classify_language("Data analist", description, LanguageConfig())
    assert decision.dutch_required is True, decision.reason


def test_english_description_with_dutch_title_accepted() -> None:
    description = (
        "As a junior data engineer you will build ETL pipelines and maintain our data warehouse. "
        "You will work with Python, SQL, Azure and Airflow in an international team. "
        "We work in English and welcome applicants from all backgrounds. "
        "You will collaborate with analysts and product teams across the Netherlands and Europe."
    )
    decision = classify_language("Junior Data Engineer", description, LanguageConfig())
    assert decision.dutch_required is False, decision.reason


def test_ambiguous_short_text_is_flagged() -> None:
    decision = classify_language("Data Analyst", "Great opportunity.", LanguageConfig())
    assert decision.dutch_required is None
    assert decision.ambiguous is True


def test_llm_fallback_only_for_ambiguous() -> None:
    calls: list[tuple[str, str]] = []

    def fake_llm(title: str, description: str):
        calls.append((title, description))
        from nl_job_hunter.models import LanguageDecision

        return LanguageDecision(
            dutch_required=False, confidence=0.9, reason="LLM says English", method="llm"
        )

    decision = classify_language(
        "Data Analyst", "Great opportunity.", LanguageConfig(), llm_classifier=fake_llm
    )
    assert decision.dutch_required is False
    assert len(calls) == 1

    calls.clear()
    classify_language(
        "Data Analyst", "Dutch is required.", LanguageConfig(), llm_classifier=fake_llm
    )
    assert calls == []


def test_strict_data_entry_rejects_mostly_dutch_text() -> None:
    description = (
        "Voor deze administratieve functie zoeken wij iemand die nauwkeurig gegevens kan invoeren. "
        "Je werkt met ons ERP-systeem en controleert de kwaliteit van master data. "
        "Je hebt oog voor detail en kunt goed zelfstandig werken. "
        "Ervaring met Excel is een vereiste. Reageren kan via de knop onderaan deze vacature. "
        "Wij bieden een tijdelijke functie met uitzicht op een vast contract in Utrecht."
    )
    config = LanguageConfig(strict_categories=["data_entry"])
    decision = classify_language(
        "Medewerker data-invoer", description, config, category="data_entry"
    )
    assert decision.dutch_required is True
