"""Retry setWebhook a few times, reporting Telegram's description."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

token = settings.telegram.bot_token

with httpx.Client(timeout=30) as client:
    host = client.get("http://127.0.0.1:20241/quicktunnel").json()["hostname"]
    url = f"https://{host}/api/telegram/webhook"
    print("target:", url)
    for attempt in range(1, 6):
        response = client.post(
            f"https://api.telegram.org/bot{token}/setWebhook",
            json={
                "url": url,
                "secret_token": settings.telegram.webhook_secret,
                "allowed_updates": ["message", "callback_query"],
                "max_connections": 10,
            },
        )
        body = response.json()
        print(attempt, response.status_code, body.get("ok"), body.get("description", ""))
        if body.get("ok"):
            break
        time.sleep(15)
    info = client.get(f"https://api.telegram.org/bot{token}/getWebhookInfo").json().get("result") or {}
    print("url:", info.get("url"), "| pending:", info.get("pending_update_count"), "| error:", info.get("last_error_message"))
