"""Free-chat replies over OpenAI-compatible providers.

Ported from App\\Services\\TelegramChatAssistant: keeps a short per-chat history
in Redis and walks a provider chain (primary, 9router, XXNX Router, Ariaseta).
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from . import cache
from .config import settings
from .providers import _chat_endpoint

log = logging.getLogger("omniclip.assistant")

HISTORY_TTL_SECONDS = 120 * 60
MAX_HISTORY_MESSAGES = 10
TEMPERATURE = 0.6

SYSTEM_PROMPT = (
    "Kamu adalah OmniClip, asisten AI di Telegram untuk membuat klip pendek dari video podcast, "
    "gaming, vlog, atau video panjang.\n"
    "\n"
    "Kemampuan yang tersedia lewat perintah:\n"
    "- /campaign untuk memulai campaign: kirim link YouTube, Google Drive, URL publik, atau upload video "
    "(maksimal 20 MB), lalu kirim brief.\n"
    "- /status untuk melihat campaign terakhir.\n"
    "- /cancel untuk membatalkan alur campaign.\n"
    "- /help untuk bantuan.\n"
    "- Kirim link YouTube langsung untuk analisis video biasa.\n"
    "\n"
    "Aturan menjawab:\n"
    "- Jawab dalam Bahasa Indonesia yang santai dan ringkas (maksimal 4 kalimat) kecuali pengguna meminta detail.\n"
    "- Jangan mengarang hasil analisis, jumlah klip, atau status render. Kalau belum ada datanya, arahkan "
    "pengguna memakai perintah yang tepat.\n"
    "- Jangan pernah menyarankan menyalin atau mengunggah ulang konten milik orang lain tanpa izin.\n"
    "- Kalau pengguna mengirim link video atau ingin membuat klip, arahkan ke /campaign atau jelaskan langkahnya."
)


def reply(chat_id: str, message: str) -> str | None:
    """Generate a reply for a normal (non-command) Telegram message."""
    history = _history(chat_id)
    history.append({"role": "user", "content": message})
    history = history[-MAX_HISTORY_MESSAGES:]

    answer: str | None = None

    for provider in _providers():
        answer = _request_reply(provider, history)
        if answer is not None:
            break

    if answer is None:
        return None

    history.append({"role": "assistant", "content": answer})
    cache.put_json(_history_key(chat_id), history[-MAX_HISTORY_MESSAGES:], HISTORY_TTL_SECONDS)

    return answer


def forget(chat_id: str) -> None:
    cache.forget(_history_key(chat_id))


def _providers() -> list[dict[str, str]]:
    primary = (settings.ai_primary_provider or "ariaseta").strip().lower()
    chain: list[dict[str, str]] = []
    seen: set[str] = set()

    for name in dict.fromkeys([primary, "ninerouter", "xxnxrouter", "ariaseta"]):
        provider = _resolve_provider(name)
        if provider is None or name in seen:
            continue
        seen.add(name)
        chain.append(provider)

    return chain


def _resolve_provider(name: str) -> dict[str, str] | None:
    api_key = {
        "ninerouter": settings.ninerouter_key,
        "tokenrouter": settings.tokenrouter_key,
        "xxnxrouter": settings.xxnx_key,
        "ariaseta": settings.ariaseta_key,
        "openrouter": settings.openrouter_key,
        "gemini": settings.gemini_api_key,
    }.get(name, "")

    if not api_key:
        return None

    if name == "ninerouter":
        return {
            "name": "9router",
            "api_key": api_key,
            "base_url": _chat_endpoint(settings.ninerouter_base_url),
            "model": settings.ninerouter_model,
        }

    if name == "tokenrouter":
        return {
            "name": "TokenRouter",
            "api_key": api_key,
            "base_url": settings.tokenrouter_base_url,
            "model": settings.tokenrouter_model,
        }
    if name == "xxnxrouter":
        return {
            "name": "XXNX Router",
            "api_key": api_key,
            "base_url": settings.xxnx_base_url,
            "model": settings.xxnx_model,
        }
    if name == "ariaseta":
        return {
            "name": "Ariaseta",
            "api_key": api_key,
            "base_url": settings.ariaseta_base_url,
            "model": settings.ariaseta_model,
        }
    if name == "openrouter":
        return {
            "name": "OpenRouter",
            "api_key": api_key,
            "base_url": settings.openrouter_base_url,
            "model": settings.openrouter_model,
        }
    if name == "gemini":
        return {
            "name": "Gemini",
            "api_key": api_key,
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "model": settings.gemini_model,
        }

    return None


def _request_reply(provider: dict[str, str], history: list[dict[str, Any]]) -> str | None:
    payload = {
        "model": provider["model"],
        "temperature": TEMPERATURE,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *history],
    }

    try:
        response = httpx.post(
            provider["base_url"],
            headers={"Authorization": f"Bearer {provider['api_key']}"},
            json=payload,
            timeout=httpx.Timeout(45.0, connect=5.0),
        )
    except httpx.HTTPError as exc:
        log.warning("%s request failed: %s", provider["name"], exc)
        return None

    if response.status_code >= 300:
        log.warning("%s returned status %s", provider["name"], response.status_code)
        return None

    try:
        body = response.json()
    except ValueError:
        log.warning("%s returned a non-JSON body", provider["name"])
        return None

    choices = body.get("choices") or []
    if not choices:
        return None

    content = (choices[0].get("message") or {}).get("content")
    text = str(content or "").strip()

    return text or None


def _history(chat_id: str) -> list[dict[str, Any]]:
    stored = cache.get_json(_history_key(chat_id))
    if not isinstance(stored, list):
        return []

    return [
        {"role": str(item.get("role", "user")), "content": str(item.get("content", ""))}
        for item in stored
        if isinstance(item, dict)
    ]


def _history_key(chat_id: str) -> str:
    return f"telegram_chat_history_{chat_id}"
