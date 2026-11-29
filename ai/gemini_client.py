"""
PROJECTIQ Gemini API client.

Uses the Google Gen AI SDK GenerateContent API. API keys are read from .env via
config.py and must never be hard-coded into source files.
"""
from __future__ import annotations

import os
from typing import Optional

from config import (
    GEMINI_API_KEY,
    GEMINI_FALLBACK_MODEL_NAME,
    GEMINI_MODEL_NAME,
    gemini_configured,
)

_client = None
_init_error: Optional[str] = None


def _get_client():
    global _client, _init_error
    if _client is not None or _init_error is not None:
        return _client
    try:
        from google import genai

        _client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=genai.types.HttpOptions(
                timeout=20_000,
                retry_options=genai.types.HttpRetryOptions(attempts=1),
            ),
        )
    except Exception as exc:  # SDK installation/configuration failure
        _init_error = f"{type(exc).__name__}: {exc}"
        _client = None
    return _client


def _friendly_error(exc: Exception) -> str:
    raw = str(exc)
    low = raw.lower()
    if "504" in low or "deadline_exceeded" in low or "deadline expired" in low:
        return "Gemini timed out (504). Your project data is saved; please try again shortly."
    if "503" in low or "unavailable" in low or "high demand" in low:
        return (
            "Gemini is temporarily unavailable or experiencing high demand (503). "
            "Your project data is saved. Please wait a little and retry."
        )
    if "429" in low or "quota" in low or "rate limit" in low or "resource_exhausted" in low:
        return (
            "Gemini API quota or rate limit was reached (429). Check your AI Studio "
            "usage/quota, wait for the limit to reset, and retry."
        )
    if "401" in low or "api key" in low or "unauthenticated" in low:
        return "Gemini authentication failed. Check GEMINI_API_KEY in your local .env file."
    if "403" in low or "permission" in low or "forbidden" in low:
        return "Gemini rejected the request. Check API access, project permissions, and quota settings."
    if "timeout" in low or "timed out" in low or "connection" in low:
        return "Could not reach Gemini. Check your internet connection and retry."
    return f"Gemini request failed ({type(exc).__name__}): {raw[:250]}"


def _is_retryable_model_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in {400, 404, 500, 502, 503, 504}:
        return True
    low = str(exc).lower()
    return any(
        marker in low
        for marker in (
            "404",
            "not found",
            "unsupported model",
            "invalid model",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "deadline_exceeded",
            "deadline expired",
            "timed out",
            "timeout",
        )
    )


def generate_text(prompt: str, system_instruction: str = "") -> str:
    """Generate text with Gemini and try configured fallback models on model/API errors."""
    if not gemini_configured():
        return (
            "Gemini is not configured yet. Copy .env.example to .env, set "
            "GEMINI_API_KEY to your own key, and restart PROJECTIQ."
        )

    client = _get_client()
    if client is None:
        return f"Gemini client could not be initialized: {_init_error or 'unknown error'}"

    from google.genai import types

    generation_config = types.GenerateContentConfig(
        temperature=float(os.getenv("CHAT_TEMPERATURE", "0.3")),
        max_output_tokens=int(os.getenv("CHAT_MAX_OUTPUT_TOKENS", "1200")),
    )
    full_prompt = f"{system_instruction.strip()}\n\n{prompt}" if system_instruction.strip() else prompt
    candidate_models = (
        GEMINI_MODEL_NAME,
        GEMINI_FALLBACK_MODEL_NAME,
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-flash-latest",
    )
    models = list(dict.fromkeys(
        name.strip().removeprefix("models/")
        for name in candidate_models
        if name and name.strip()
    ))

    last_error = None
    for model_name in models:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=full_prompt,
                config=generation_config,
            )
            answer = (getattr(response, "text", None) or "").strip()
            if answer:
                return answer
            return "Gemini responded without text. Please rephrase the question and try again."
        except Exception as exc:  # external API failures
            last_error = exc
            low = str(exc).lower()
            if "429" in low or "quota" in low or "rate limit" in low:
                return _friendly_error(exc)
            if "401" in low or "unauthenticated" in low or "403" in low or "permission" in low:
                return _friendly_error(exc)
            if not _is_retryable_model_error(exc):
                return _friendly_error(exc)

    if last_error is not None:
        if all(
            marker in str(last_error).lower()
            for marker in ("404", "not found", "unsupported model", "invalid model")
        ):
            return (
                "None of the configured Gemini models is available to this API key. "
                "Choose a model enabled for your key in GEMINI_MODEL."
            )
        return _friendly_error(last_error)
    return "No Gemini model is configured. Set GEMINI_MODEL and retry."


def gemini_status_message() -> str:
    if gemini_configured():
        return f"Gemini API key detected · model: {GEMINI_MODEL_NAME}. API availability can vary."
    return "Gemini API key not configured. Add your own GEMINI_API_KEY to .env to enable AI-generated responses."
