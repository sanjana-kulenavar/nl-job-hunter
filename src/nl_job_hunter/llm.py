from __future__ import annotations

import json
import logging
import os
import re

import httpx

from .config import AppConfig
from .models import LanguageDecision

logger = logging.getLogger("nl_job_hunter.llm")

SYSTEM_PROMPT = """You classify Dutch job vacancies for a candidate who speaks English only.
Decide whether the role effectively REQUIRES Dutch.

Rules:
- "Dutch is a plus", "nice to have", "preferred" or "advantage" => dutch_required = no.
- A posting written in Dutch that asks the applicant to speak Dutch => yes.
- An English-language posting with no Dutch requirement => no.
- Spanish, German, French or other language requirements do not count as Dutch.
- Return ONLY valid JSON with keys: dutch_required ("yes", "no", or "unclear"), reason (short), confidence (0-1).
Be conservative: if the evidence is genuinely ambiguous, use "unclear"."""


class LLMClassifier:
    def __init__(self, config: AppConfig) -> None:
        self.settings = config.language.llm
        self.timeout = config.llm.request_timeout_seconds
        self.calls = 0

    @property
    def available(self) -> bool:
        return bool(self.settings.enabled and os.getenv(self.settings.api_key_env))

    def __call__(self, title: str, description: str) -> LanguageDecision:
        if not self.available:
            return LanguageDecision(
                dutch_required=None,
                confidence=0,
                reason="LLM disabled or API key missing",
                ambiguous=True,
                method="llm",
            )
        if self.calls >= self.settings.max_calls_per_run:
            return LanguageDecision(
                dutch_required=None,
                confidence=0,
                reason="LLM call budget exhausted",
                ambiguous=True,
                method="llm",
            )
        self.calls += 1
        user_prompt = f"TITLE:\n{title}\n\nDESCRIPTION:\n{description[:7000]}"
        if self.settings.provider == "anthropic":
            payload = self._call_anthropic(user_prompt)
        else:
            payload = self._call_openai_compatible(user_prompt)
        return self._parse(payload)

    def _call_openai_compatible(self, user_prompt: str) -> str:
        api_key = os.getenv(self.settings.api_key_env, "")
        url = self.settings.base_url.rstrip("/") + "/chat/completions"
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.model,
                "temperature": 0,
                "max_tokens": 150,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def _call_anthropic(self, user_prompt: str) -> str:
        api_key = os.getenv(self.settings.api_key_env, "")
        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.model,
                "max_tokens": 150,
                "temperature": 0,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["content"][0]["text"]

    @staticmethod
    def _parse(raw: str) -> LanguageDecision:
        text = raw.strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return LanguageDecision(
                dutch_required=None,
                confidence=0,
                reason="LLM returned non-JSON",
                ambiguous=True,
                method="llm",
            )
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return LanguageDecision(
                dutch_required=None,
                confidence=0,
                reason="LLM returned invalid JSON",
                ambiguous=True,
                method="llm",
            )
        value = str(data.get("dutch_required", "unclear")).lower()
        if value not in {"yes", "no"}:
            required = None
        else:
            required = value == "yes"
        try:
            confidence = float(data.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        return LanguageDecision(
            dutch_required=required,
            confidence=max(0.0, min(1.0, confidence)),
            reason=str(data.get("reason") or "LLM classification"),
            ambiguous=required is None,
            method="llm",
        )


def build_llm_classifier(config: AppConfig) -> LLMClassifier | None:
    classifier = LLMClassifier(config)
    if classifier.available:
        return classifier
    if config.language.llm.enabled:
        logger.warning(
            "LLM language fallback is enabled but %s is not set; using rules only",
            config.language.llm.api_key_env,
        )
    return None
