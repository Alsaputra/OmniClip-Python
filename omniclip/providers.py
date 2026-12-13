"""AI provider chain: 9router as primary, OpenAI-compatible fallbacks after it."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Callable

import httpx

from .config import settings

log = logging.getLogger("omniclip.providers")


class ProviderError(RuntimeError):
    pass


@dataclass
class Provider:
    name: str
    label: str
    call: Callable[[str, str], str]


def _chat_endpoint(base_url: str) -> str:
    """Accept either an API root (…/v1) or a full chat completions URL."""
    base = (base_url or "").rstrip("/")
    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"


def _post_openai_compatible(base_url: str, api_key: str, model: str, system_prompt: str,
                            chunk: str, extras: dict | None = None, timeout: int = 300) -> str:
    if not api_key:
        raise ProviderError(f"missing api key for {model}")
    body: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": chunk},
        ],
        "temperature": 0.4,
    }
    if extras:
        body.update(extras)
    try:
        response = httpx.post(
            base_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=body,
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        raise ProviderError(str(exc)) from exc
    if response.status_code >= 300:
        raise ProviderError(f"HTTP {response.status_code}: {response.text[:200]}")
    return _extract_content(response.text)


def _extract_content(raw: str) -> str:
    """Decode a chat completion body, tolerating SSE prefixes and prose wrappers."""
    text = (raw or "").strip()
    if text.startswith("data:"):
        text = text.split("data:", 1)[1].strip()
        text = text.split("\n\n")[0].strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ProviderError(f"unexpected response shape: {exc}") from exc
        try:
            payload = json.loads(text[start:end + 1])
        except json.JSONDecodeError as inner:
            raise ProviderError(f"unexpected response shape: {inner}") from inner
    try:
        return payload["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"unexpected response shape: {exc}") from exc


def call_gemini(system_prompt: str, chunk: str) -> str:
    if not settings.gemini_api_key:
        raise ProviderError("gemini api key missing")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": chunk}]}],
        "generationConfig": {"temperature": 0.4},
    }
    try:
        response = httpx.post(url, params={"key": settings.gemini_api_key}, json=body, timeout=300)
    except httpx.HTTPError as exc:
        raise ProviderError(str(exc)) from exc
    if response.status_code >= 300:
        raise ProviderError(f"HTTP {response.status_code}: {response.text[:200]}")
    try:
        candidates = response.json()["candidates"]
        parts = candidates[0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts)
    except (KeyError, IndexError) as exc:
        raise ProviderError(f"unexpected gemini shape: {exc}") from exc


def call_ariaseta(system_prompt: str, chunk: str) -> str:
    return _post_openai_compatible(
        _chat_endpoint(settings.ariaseta_base_url), settings.ariaseta_key, settings.ariaseta_model, system_prompt, chunk
    )


def call_tokenrouter(system_prompt: str, chunk: str) -> str:
    return _post_openai_compatible(
        _chat_endpoint(settings.tokenrouter_base_url),
        settings.tokenrouter_key,
        settings.tokenrouter_model,
        system_prompt,
        chunk,
    )


def call_openrouter(system_prompt: str, chunk: str) -> str:
    return _post_openai_compatible(
        _chat_endpoint(settings.openrouter_base_url),
        settings.openrouter_key,
        settings.openrouter_model,
        system_prompt,
        chunk,
        extras={"response_format": {"type": "json_object"}},
    )


def call_xxnx(system_prompt: str, chunk: str) -> str:
    return _post_openai_compatible(
        _chat_endpoint(settings.xxnx_base_url), settings.xxnx_key, settings.xxnx_model, system_prompt, chunk
    )


def call_ninerouter(system_prompt: str, chunk: str) -> str:
    # 9router's JSON mode mangles the body (verified: `{"a": # 1}`), so it stays
    # on the plain chat contract. Streaming is off, but some upstreams still
    # answer with SSE, which _extract_content already unwraps.
    return _post_openai_compatible(
        _chat_endpoint(settings.ninerouter_base_url),
        settings.ninerouter_key,
        settings.ninerouter_model,
        system_prompt,
        chunk,
    )


def build_chain() -> list[Provider]:
    chain: list[Provider] = []
    seen: set[str] = set()

    def add(name: str, label: str, fn: Callable[[str, str], str], key: str) -> None:
        if name in seen or not key:
            return
        seen.add(name)
        chain.append(Provider(name=name, label=label, call=fn))

    primary = (settings.ai_primary_provider or "ninerouter").lower()
    if primary == "tokenrouter":
        add("tokenrouter", "TokenRouter", call_tokenrouter, settings.tokenrouter_key)
    elif primary == "ariaseta":
        add("ariaseta", "Ariaseta", call_ariaseta, settings.ariaseta_key)
    elif primary == "gemini":
        add("gemini", "Gemini", call_gemini, settings.gemini_api_key)
    else:
        add("ninerouter", "9router", call_ninerouter, settings.ninerouter_key)

    add("xxnxrouter", "XXNX Router (Fallback)", call_xxnx, settings.xxnx_key)
    add("openrouter", "OpenRouter (Fallback)", call_openrouter, settings.openrouter_key)
    add("ariaseta", "Ariaseta (Fallback)", call_ariaseta, settings.ariaseta_key)
    add("gemini", "Gemini (Fallback)", call_gemini, settings.gemini_api_key)
    return chain


def call_with_fallback(chain: list[Provider], system_prompt: str, chunk: str, start_index: int = 0) -> tuple[str, str, int]:
    """Return (text, label, index_used). Raises ProviderError when all fail."""
    last_error: Exception | None = None
    for index in range(start_index, len(chain)):
        provider = chain[index]
        try:
            return provider.call(system_prompt, chunk), provider.label, index
        except ProviderError as exc:
            last_error = exc
            log.warning("%s failed: %s", provider.label, exc)
    raise ProviderError(str(last_error) if last_error else "no providers configured")
