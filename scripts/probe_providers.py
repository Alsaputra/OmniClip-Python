"""Probe every configured AI/transcription provider with a 1-token request.

Prints provider name, HTTP status and latency. Never prints keys.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

PROBES = [
    ("gemini", settings.gemini_api_key),
    ("ariaseta", settings.ariaseta_key),
    ("tokenrouter", settings.tokenrouter_key),
    ("openrouter", settings.openrouter_key),
    ("xxnxrouter", settings.xxnx_key),
    ("groq", settings.groq_api_key),
    ("openai", settings.openai_api_key),
    ("youtube", settings.youtube_api_key),
    ("n8n", settings.n8n_api_key),
    ("telegram", settings.telegram.bot_token),
]


def timed(label: str, fn) -> None:
    started = time.perf_counter()
    try:
        status, detail = fn()
    except Exception as exc:  # noqa: BLE001
        status, detail = "exception", str(exc)[:120]
    print(f"{label:14} {str(status):10} {time.perf_counter() - started:6.2f}s  {detail}")


def probe_gemini() -> tuple[str, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    body = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}],
            "generationConfig": {"maxOutputTokens": 1}}
    response = httpx.post(url, params={"key": settings.gemini_api_key}, json=body, timeout=60)
    return str(response.status_code), response.text[:100].replace("\n", " ")


def probe_openai_like(name: str, base: str, key: str, model: str) -> tuple[str, str]:
    body = {"model": model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}
    response = httpx.post(base, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=60)
    return str(response.status_code), response.text[:100].replace("\n", " ")


def probe_telegram() -> tuple[str, str]:
    response = httpx.get(f"https://api.telegram.org/bot{settings.telegram.bot_token}/getWebhookInfo", timeout=30)
    data = response.json()
    info = data.get("result") or {}
    return str(response.status_code), f"url={info.get('url') or '(none)'} pending={info.get('pending_update_count')}"


def probe_youtube() -> tuple[str, str]:
    response = httpx.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={"part": "id", "id": "dQw4w9WgXcQ", "key": settings.youtube_api_key},
        timeout=30,
    )
    return str(response.status_code), ("ok" if response.status_code == 200 else response.text[:100])


def probe_n8n() -> tuple[str, str]:
    response = httpx.get(f"{settings.n8n_base_url.rstrip('/')}/api/v1/workflows",
                         headers={"X-N8N-API-KEY": settings.n8n_api_key}, timeout=30, params={"limit": 1})
    return str(response.status_code), ("ok" if response.status_code == 200 else response.text[:100])


print("configured providers:", [name for name, key in PROBES if key])
for name, key in PROBES:
    if not key:
        continue
    if name == "gemini":
        timed(name, probe_gemini)
    elif name == "ariaseta":
        timed(name, lambda: probe_openai_like(name, settings.ariaseta_base_url, settings.ariaseta_key, settings.ariaseta_model))
    elif name == "tokenrouter":
        timed(name, lambda: probe_openai_like(name, settings.tokenrouter_base_url, settings.tokenrouter_key, settings.tokenrouter_model))
    elif name == "openrouter":
        timed(name, lambda: probe_openai_like(name, settings.openrouter_base_url, settings.openrouter_key, settings.openrouter_model))
    elif name == "xxnxrouter":
        timed(name, lambda: probe_openai_like(name, settings.xxnx_base_url, settings.xxnx_key, settings.xxnx_model))
    elif name == "telegram":
        timed(name, probe_telegram)
    elif name == "youtube":
        timed(name, probe_youtube)
    elif name == "n8n":
        timed(name, probe_n8n)
    else:
        print(f"{name:14} skipped (no probe implemented)")
