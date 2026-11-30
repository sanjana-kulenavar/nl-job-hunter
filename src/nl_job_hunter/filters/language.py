from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from langdetect import DetectorFactory, LangDetectException, detect_langs

from ..config import LanguageConfig
from ..models import LanguageDecision

DetectorFactory.seed = 0

# These are deliberately phrase-based rather than a single "dutch" keyword:
# mentioning Dutch is not the same as requiring it.
DUTCH_REQUIRED_PATTERNS = [
    # English
    "dutch is required",
    "dutch required",
    "dutch is mandatory",
    "dutch mandatory",
    "dutch is a must",
    "dutch is essential",
    "dutch is necessary",
    "dutch is a requirement",
    "dutch language required",
    "dutch language skills",
    "dutch language is required",
    "requires dutch",
    "require dutch",
    "required dutch",
    "must speak dutch",
    "must be fluent in dutch",
    "must have fluent dutch",
    "fluent in dutch",
    "fluent dutch",
    "dutch fluency",
    "dutch speaking",
    "native dutch",
    "dutch native",
    "dutch mother tongue",
    "mother tongue dutch",
    "dutch as first language",
    "first language dutch",
    "dutch and english fluent",
    "fluent in both dutch and english",
    "fluent in english and dutch",
    "excellent command of dutch",
    "excellent dutch",
    "good command of dutch",
    "good dutch",
    "strong dutch",
    "proficiency in dutch",
    "proficient in dutch",
    "working proficiency in dutch",
    "conversational dutch",
    "business fluent dutch",
    "bilingual dutch",
    "command of the dutch language",
    "knowledge of dutch is required",
    "speak dutch",
    "speaks dutch",
    "dutch speaker",
    "dutch-speaking",
    "nederlands vereist",
    "nederlandse taal vereist",
    "nederlandse taal is vereist",
    "nederlandse taal is verplicht",
    "nederlands is vereist",
    "nederlands is verplicht",
    "nederlands verplicht",
    "nederlands is een vereiste",
    "vloeiend nederlands",
    "nederlands vloeiend",
    "nederlands is een must",
    "nederlands is noodzakelijk",
    "nederlands nodig",
    "beheersing van de nederlandse taal",
    "beheersing van het nederlands",
    "uitstekende beheersing van het nederlands",
    "goede beheersing van de nederlandse taal",
    "kennis van de nederlandse taal",
    "nederlandssprekend",
    "nederlandssprekende",
    "nederlands sprekend",
    "nederlandstalig",
    "nederlandstalige",
    "voertaal nederlands",
    "voertaal is nederlands",
    "werktaal nederlands",
    "nederlands is de voertaal",
    "moedertaal nederlands",
    "nederlands als moedertaal",
    "nederlands spreken",
    "spreek je nederlands",
    "je spreekt vloeiend nederlands",
    "zowel nederlands als engels",
    "nederlands en engels vloeiend",
    "nederlands op moedertaalniveau",
    "nv niveau nederlands",
    "goed nederlands",
    "uitstekend nederlands",
    "vloeiend in nederlands",
    "nederlands is essentieel",
]

DUTCH_NEGATED_PATTERNS = [
    "no dutch required",
    "no dutch language required",
    "no dutch needed",
    "dutch is not required",
    "dutch not required",
    "dutch is not mandatory",
    "dutch not mandatory",
    "dutch is not necessary",
    "dutch not necessary",
    "dutch not needed",
    "not necessary to speak dutch",
    "you do not need to speak dutch",
    "you don t need to speak dutch",
    "do not need dutch",
    "without dutch",
    "english only",
    "english is sufficient",
    "english is enough",
    "dutch is not a requirement",
    "not a dutch speaking role",
    "geen nederlands vereist",
    "geen nederlandse taal vereist",
    "nederlands niet vereist",
    "nederlands is niet vereist",
    "nederlands niet nodig",
    "nederlands is niet nodig",
    "geen nederlands nodig",
    "niet nodig om nederlands te spreken",
    "je hoeft geen nederlands te spreken",
    "hoeft geen nederlands",
    "nederlands niet verplicht",
    "nederlands is niet verplicht",
    "engels is voldoende",
    "engels voldoende",
    "alleen engels",
    "niet nederlandssprekend",
]

DUTCH_PLUS_PATTERNS = [
    "dutch is a plus",
    "dutch is a nice to have",
    "dutch is nice to have",
    "dutch nice to have",
    "dutch is preferred",
    "dutch preferred",
    "dutch is beneficial",
    "dutch beneficial",
    "dutch is an advantage",
    "dutch an advantage",
    "knowledge of dutch is a plus",
    "dutch would be a plus",
    "dutch is advantageous",
    "dutch is a bonus",
    "plus if you speak dutch",
    "dutch speaking is a plus",
    "nederlands is een plus",
    "nederlands is een pluspunt",
    "nederlands is een pre",
    "nederlands is een pré",
    "nederlands is een voordeel",
    "kennis van nederlands is een plus",
    "nederlands is wenselijk",
    "nederlands is gewenst",
    "nederlands is een bonus",
]

DUTCH_STOPWORDS = {
    "de",
    "het",
    "een",
    "en",
    "van",
    "voor",
    "met",
    "op",
    "in",
    "is",
    "je",
    "jij",
    "wij",
    "we",
    "dat",
    "die",
    "niet",
    "zijn",
    "wordt",
    "als",
    "bij",
    "om",
    "aan",
    "ons",
    "onze",
    "deze",
    "maar",
    "ook",
    "heeft",
    "hebben",
    "kunnen",
    "werken",
    "werk",
    "vacature",
    "functie",
    "ervaring",
    "kennis",
    "gezocht",
    "medewerker",
    "binnen",
    "tussen",
    "door",
    "over",
    "naar",
    "dan",
    "nog",
    "wel",
    "geen",
    "omdat",
    "waar",
    "hoe",
    "wat",
    "wie",
    "hun",
    "haar",
    "hem",
    "jouw",
    "jullie",
    "zullen",
    "moet",
    "moeten",
    "kan",
    "kunt",
    "bent",
    "ben",
    "ik",
    "mijn",
    "graag",
    "solliciteer",
    "solliciteren",
    "omschrijving",
    "verantwoordelijkheden",
    "eisen",
    "wat wij bieden",
    "goede",
    "sterke",
    "minimaal",
    "jaar",
}

ENGLISH_STOPWORDS = {
    "the",
    "and",
    "of",
    "to",
    "in",
    "for",
    "with",
    "on",
    "is",
    "you",
    "we",
    "that",
    "this",
    "are",
    "as",
    "be",
    "our",
    "your",
    "will",
    "have",
    "has",
    "from",
    "at",
    "an",
    "or",
    "by",
    "not",
    "can",
    "team",
    "work",
    "working",
    "role",
    "experience",
    "knowledge",
    "looking",
    "within",
    "who",
    "what",
    "how",
    "their",
    "they",
    "it",
    "he",
    "she",
    "i",
    "my",
    "apply",
    "job",
    "position",
    "requirements",
    "responsibilities",
    "offer",
    "good",
    "strong",
    "minimum",
    "years",
}

LETTER_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
WORD_RE = re.compile(r"[a-z][a-z'-]{1,}", re.IGNORECASE)

LLMClassifier = Callable[[str, str], LanguageDecision]


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"[\u00a0\s]+", " ", text)
    return text.strip()


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(phrase).replace(r"\ ", r"[\s\-]+")
    return re.compile(rf"(?<![\w]){escaped}(?![\w])", re.IGNORECASE)


def _matches(text: str, phrases: list[str]) -> str | None:
    normalized = (
        normalize_text(text)
        .lower()
        .replace(" - ", " ")
        .replace("-", " ")
        .replace("'", " ")
    )
    for phrase in phrases:
        pattern = _phrase_pattern(phrase.lower())
        if pattern.search(normalized):
            return phrase
    return None


def _language_scores(text: str) -> tuple[float, float, str]:
    """Return (dutch_probability, english_probability, method)."""
    clean = normalize_text(text)
    words = LETTER_RE.findall(clean.lower())
    if len(words) < 12:
        return 0.0, 0.0, "too-short"

    dutch_hits = sum(1 for word in words if word in DUTCH_STOPWORDS)
    english_hits = sum(1 for word in words if word in ENGLISH_STOPWORDS)
    heuristic_total = dutch_hits + english_hits
    heuristic_nl = dutch_hits / heuristic_total if heuristic_total >= 8 else 0.0
    heuristic_en = english_hits / heuristic_total if heuristic_total >= 8 else 0.0

    try:
        detected = detect_langs(clean[:6000])
        probabilities = {item.lang: item.prob for item in detected}
        nl_prob = probabilities.get("nl", 0.0)
        en_prob = probabilities.get("en", 0.0)
        if nl_prob >= 0.55 or en_prob >= 0.55:
            return max(nl_prob, heuristic_nl * 0.7), max(en_prob, heuristic_en * 0.7), "langdetect"
    except LangDetectException:
        pass

    return heuristic_nl, heuristic_en, "heuristic"


def _short_text_is_english(text: str) -> bool:
    words = LETTER_RE.findall(text.lower())
    if not words:
        return False
    dutch = sum(1 for word in words if word in DUTCH_STOPWORDS)
    english = sum(1 for word in words if word in ENGLISH_STOPWORDS)
    return english >= 2 and english > dutch


def classify_language(
    title: str,
    description: str,
    config: LanguageConfig,
    *,
    category: str = "",
    llm_classifier: LLMClassifier | None = None,
) -> LanguageDecision:
    """Classify whether a vacancy effectively requires Dutch.

    Rules handle explicit requirements/negations and language dominance.
    An optional LLM is called only for genuinely ambiguous postings.
    """
    config = config or LanguageConfig()
    description = normalize_text(description)
    title = normalize_text(title)
    combined = f"{title}\n{description}"
    strict = category in set(config.strict_categories)

    required_patterns = list(DUTCH_REQUIRED_PATTERNS) + list(
        config.extra_dutch_required_patterns
    )
    plus_patterns = list(DUTCH_PLUS_PATTERNS) + list(config.extra_dutch_plus_patterns)

    # Negations first: "Dutch is not required" must never be a hard reject.
    negated = _matches(combined, DUTCH_NEGATED_PATTERNS)
    if negated:
        return LanguageDecision(
            dutch_required=False,
            confidence=0.96,
            reason=f"Explicitly says Dutch is not required ('{negated}')",
            is_plus=False,
        )

    plus = _matches(combined, plus_patterns)
    if plus:
        return LanguageDecision(
            dutch_required=False,
            confidence=0.82,
            reason=f"Dutch is only a plus/nice-to-have ('{plus}')",
            is_plus=True,
        )

    required = _matches(combined, required_patterns)
    if required:
        return LanguageDecision(
            dutch_required=True,
            confidence=0.98,
            reason=f"Explicit Dutch requirement ('{required}')",
            method="rules",
        )

    nl_prob, en_prob, method = _language_scores(description)
    min_chars = config.min_description_chars_for_language_detection
    short_description = len(description) < min_chars

    if short_description:
        if _short_text_is_english(description) and not _matches(title, required_patterns):
            return LanguageDecision(
                dutch_required=False,
                confidence=0.65,
                reason="Short English description with no Dutch requirement",
                dutch_ratio=nl_prob,
                english_ratio=en_prob,
                method="short-text",
            )
        ambiguous = LanguageDecision(
            dutch_required=None,
            confidence=0.25,
            reason="Posting too short to determine language confidently",
            dutch_ratio=nl_prob,
            english_ratio=en_prob,
            ambiguous=True,
            method="short-text",
        )
        if llm_classifier:
            try:
                llm_decision = llm_classifier(title, description)
                if llm_decision.dutch_required is not None:
                    return llm_decision
            except Exception as exc:
                ambiguous.reason += f"; LLM error: {exc}"
        return ambiguous

    # A posting written mostly in Dutch is not an English-language role. This
    # matters especially for data entry/admin, where Dutch is routine.
    dutch_threshold = 0.30 if strict else 0.55
    if nl_prob >= dutch_threshold and nl_prob > en_prob:
        return LanguageDecision(
            dutch_required=True,
            confidence=min(0.99, 0.6 + nl_prob / 3),
            reason=(
                "Posting is written primarily in Dutch"
                + (" (strict data-entry/admin rule)" if strict else "")
            ),
            dutch_ratio=nl_prob,
            english_ratio=en_prob,
            method=method,
        )

    if en_prob >= 0.55 and en_prob > nl_prob:
        return LanguageDecision(
            dutch_required=False,
            confidence=min(0.97, 0.55 + en_prob / 3),
            reason="Posting is written in English and no Dutch requirement was found",
            dutch_ratio=nl_prob,
            english_ratio=en_prob,
            method=method,
        )

    if nl_prob >= 0.25 or en_prob < 0.35:
        ambiguous = LanguageDecision(
            dutch_required=None,
            confidence=0.4,
            reason="Mixed or uncertain posting language",
            dutch_ratio=nl_prob,
            english_ratio=en_prob,
            ambiguous=True,
            method=method,
        )
    else:
        ambiguous = LanguageDecision(
            dutch_required=None,
            confidence=0.35,
            reason="Could not determine posting language reliably",
            dutch_ratio=nl_prob,
            english_ratio=en_prob,
            ambiguous=True,
            method=method,
        )

    if llm_classifier:
        try:
            llm_decision = llm_classifier(title, description)
            if llm_decision.dutch_required is not None:
                return llm_decision
            ambiguous.reason += f"; LLM was also unclear ({llm_decision.reason})"
            return ambiguous
        except Exception as exc:  # LLM must never break the pipeline
            ambiguous.reason += f"; LLM error: {exc}"
    return ambiguous
