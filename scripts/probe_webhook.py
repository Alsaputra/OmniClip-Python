"""Verify the tunnel webhook URL reaches the app, and surface Telegram's error."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

with httpx.Client(timeout=30) as client:
    metrics = client.get("http://127.0.0.1:20241/quicktunnel").json()
    host = metrics.get("hostname")
    print("hostname:", host)
    url = f"https://{host}/api/telegram/webhook"

    local = client.get("http://127.0.0.1:9120/health")
    print("local health:", local.status_code, local.text[:80])

    try:
        public = client.get(f"https://{host}/health")
        print("public health:", public.status_code, public.text[:80])
    except httpx.HTTPError as exc:
        print("public health failed:", exc)

    response = client.post(
        f"https://api.telegram.org/bot{settings.telegram.bot_token}/setWebhook",
        json={
            "url": url,
            "secret_token": settings.telegram.webhook_secret,
            "allowed_updates": ["message", "callback_query"],
            "max_connections": 10,
        },
    )
    print("setWebhook:", response.status_code, response.text[:200])

    info = client.get(f"https://api.telegram.org/bot{settings.telegram.bot_token}/getWebhookInfo")
    payload = info.json().get("result") or {}
    print("info url:", payload.get("url"))
    print("info error:", payload.get("last_error_message"))
    print("pending:", payload.get("pending_update_count"), "secret set:", bool(settings.telegram.webhook_secret))
