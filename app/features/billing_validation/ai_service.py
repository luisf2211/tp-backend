"""
AI service — generates natural-language explanations for billing discrepancies.

Supports two providers (configured via AI_PROVIDER env var):
  - "groq"   → free tier, llama-3.1-8b-instant (default)
  - "openai" → gpt-4o-mini, requires paid credits

Contract:
- Never called for ValidationStatus.OK records.
- Never makes any validation decision — only explains discrepancies.
- Returns (explanation, suggestion) tuple; raises AIServiceError on failure.
"""

from __future__ import annotations

import logging
from typing import Tuple

from app.config import settings
from app.shared.exceptions import AIServiceError
from app.shared.models import ValidationResult

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are a billing compliance specialist. "
    "You receive structured billing discrepancy data and must:\n"
    "1. Explain the issue in 1–2 concise, professional sentences.\n"
    "2. Suggest a specific corrective action in 1–2 sentences.\n"
    "Do not re-state obvious numbers; focus on root-cause reasoning and next steps.\n"
    "Format your response as:\n"
    "EXPLANATION: <text>\n"
    "SUGGESTION: <text>"
)


def _build_user_prompt(result: ValidationResult) -> str:
    return (
        f"Employee: {result.employee}\n"
        f"Project: {result.project}\n"
        f"Issue type: {result.issue.value}\n"
        f"Details: {result.details}\n"
    )


def _parse_ai_response(content: str) -> Tuple[str, str]:
    explanation = ""
    suggestion = ""
    for line in content.splitlines():
        line = line.strip()
        if line.upper().startswith("EXPLANATION:"):
            explanation = line.split(":", 1)[-1].strip()
        elif line.upper().startswith("SUGGESTION:"):
            suggestion = line.split(":", 1)[-1].strip()
    if not explanation:
        explanation = content.strip()
    if not suggestion:
        suggestion = "Please review the billing entry and correct it accordingly."
    return explanation, suggestion


def _call_groq(prompt: str) -> str:
    from groq import Groq, APIError, AuthenticationError, RateLimitError

    if not settings.GROQ_API_KEY:
        raise AIServiceError("GROQ_API_KEY is not configured.")

    client = Groq(api_key=settings.GROQ_API_KEY)
    try:
        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            temperature=settings.AI_TEMPERATURE,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
        )
        return response.choices[0].message.content or ""
    except AuthenticationError as exc:
        raise AIServiceError("Groq authentication failed. Check GROQ_API_KEY.") from exc
    except RateLimitError as exc:
        raise AIServiceError("Groq rate limit reached. Try again shortly.") from exc
    except APIError as exc:
        raise AIServiceError(f"Groq API error: {exc}") from exc


def _call_openai(prompt: str) -> str:
    from openai import OpenAI, OpenAIError, RateLimitError, AuthenticationError

    if not settings.OPENAI_API_KEY:
        raise AIServiceError("OPENAI_API_KEY is not configured.")

    client = OpenAI(api_key=settings.OPENAI_API_KEY)
    try:
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            temperature=settings.AI_TEMPERATURE,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
        )
        return response.choices[0].message.content or ""
    except AuthenticationError as exc:
        raise AIServiceError("OpenAI authentication failed. Check OPENAI_API_KEY.") from exc
    except RateLimitError as exc:
        raise AIServiceError("OpenAI quota exceeded. Add credits at platform.openai.com/billing.") from exc
    except OpenAIError as exc:
        raise AIServiceError(f"OpenAI request failed: {exc}") from exc


def explain_discrepancy(result: ValidationResult) -> Tuple[str, str]:
    """
    Call the configured AI provider and return (explanation, suggestion).

    Provider is selected via settings.AI_PROVIDER ("groq" | "openai").
    Raises AIServiceError on any failure.
    """
    prompt = _build_user_prompt(result)
    provider = settings.AI_PROVIDER.lower()

    if provider == "groq":
        raw = _call_groq(prompt)
    elif provider == "openai":
        raw = _call_openai(prompt)
    else:
        raise AIServiceError(f"Unknown AI_PROVIDER '{provider}'. Use 'groq' or 'openai'.")

    explanation, suggestion = _parse_ai_response(raw)
    logger.debug("AI [%s] for %s/%s: %s", provider, result.employee, result.project, explanation)
    return explanation, suggestion
