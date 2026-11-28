"""Thin wrapper around the google-genai SDK: video parts + validated JSON output."""

from __future__ import annotations

import logging
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from .config import get_settings

log = logging.getLogger("cutback.gemini")
T = TypeVar("T", bound=BaseModel)


class GeminiError(RuntimeError):
    pass


def available() -> bool:
    s = get_settings()
    return bool(s.gemini_api_key) and not s.cutback_mock


@lru_cache
def client() -> genai.Client:
    key = get_settings().gemini_api_key
    if not key:
        raise GeminiError("GEMINI_API_KEY is not set (add it to .env.local or set CUTBACK_MOCK=1)")
    # timeout is in ms; the SDK also passes it to the server as its deadline
    timeout_ms = int(get_settings().gemini_timeout_sec * 1000)
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_ms))


def video_part(path: Path) -> Any:
    """Inline bytes for small files, Files API (polled until ACTIVE) for big ones."""
    s = get_settings()
    if path.stat().st_size <= s.gemini_inline_max_mb * 1024 * 1024:
        return types.Part.from_bytes(data=path.read_bytes(), mime_type="video/mp4")
    f = client().files.upload(file=str(path), config=types.UploadFileConfig(mime_type="video/mp4"))
    deadline = time.time() + 180
    while f.state and f.state.name == "PROCESSING":
        if time.time() > deadline:
            raise GeminiError(f"Gemini file processing timed out for {path.name}")
        time.sleep(2)
        f = client().files.get(name=f.name)
    if f.state and f.state.name == "FAILED":
        raise GeminiError(f"Gemini could not process {path.name}")
    return f


_FRIENDLY = {
    400: "Gemini rejected the request (400). Check the model name and inputs",
    401: "GEMINI_API_KEY was rejected (401). Check the key in .env.local",
    402: "Gemini prepaid credits are used up (402). Top up billing at https://ai.studio/projects",
    403: "This key has no access to the model (403). Check the key's project and permissions",
    404: "Gemini model not found (404). Check GEMINI_MODEL in .env.local",
    429: "Gemini rate limit or quota hit (429). Wait a minute or raise the quota",
    503: "Gemini model is overloaded right now (503). Try again or switch GEMINI_MODEL",
    504: "Gemini took too long to answer (504). Try again or raise GEMINI_TIMEOUT_SEC",
}


def _friendly(e: errors.APIError) -> str:
    base = _FRIENDLY.get(e.code)
    return base if base else f"Gemini API error {e.code}: {str(e)[:200]}"


def generate_json(contents: list[Any], schema: type[T], *, model: str | None = None,
                  system: str | None = None, temperature: float | None = None,
                  retries: int | None = None) -> T:
    """Call Gemini with structured output and return a validated `schema` instance.

    Tries `model` (default GEMINI_MODEL), then GEMINI_FALLBACK_MODEL if the first
    one fails (overloaded, timed out, invalid output...). Raises GeminiError when
    every model has failed.
    """
    s = get_settings()
    models = list(dict.fromkeys(m for m in (model or s.gemini_model, s.gemini_fallback_model) if m))
    errors_seen: list[str] = []
    for m in models:
        try:
            return _generate_with_retries(m, contents, schema, system, temperature,
                                          s.gemini_max_retries if retries is None else retries)
        except GeminiError as e:
            log.warning("Gemini model %s failed: %s", m, e)
            errors_seen.append(f"{m}: {e}")
    raise GeminiError(errors_seen[0] if len(errors_seen) == 1 else "; ".join(errors_seen))


def _generate_with_retries(model: str, contents: list[Any], schema: type[T], system: str | None,
                           temperature: float | None, retries: int) -> T:
    """Invalid or empty JSON is retried with the validation error fed back;
    429/5xx are retried with a short backoff."""
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        system_instruction=system,
        temperature=temperature,
    )
    attempt_contents = list(contents)
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client().models.generate_content(model=model, contents=attempt_contents, config=config)
            if isinstance(resp.parsed, schema):
                return resp.parsed
            text = resp.text
            if not text:
                reason = resp.candidates[0].finish_reason if resp.candidates else resp.prompt_feedback
                raise GeminiError(f"Empty response from {model} (reason: {reason})")
            return schema.model_validate_json(text)
        except (ValidationError, ValueError, GeminiError) as e:
            last = e
            log.warning("Gemini %s attempt %d invalid: %s", model, attempt + 1, e)
            attempt_contents = list(contents) + [
                f"Your previous answer was rejected: {str(e)[:400]}. Return only valid JSON matching the schema."
            ]
        except errors.APIError as e:
            last = e
            log.warning("Gemini %s attempt %d API error %s: %s", model, attempt + 1, e.code, str(e)[:200])
            if e.code in (429, 500, 502, 503) and attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            raise GeminiError(_friendly(e)) from e
    raise GeminiError(f"Invalid output after {retries + 1} attempts: {str(last)[:200]}")
