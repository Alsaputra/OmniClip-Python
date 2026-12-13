"""Try the Telegram webhook end to end with a signed update from the allowed chat."""
from __future__ import annotations

import secrets
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

BASE = "https://niaga-omniclip.43.173.53.207.sslip.io"
CHAT = int((settings.telegram.allowed_chat_ids or "0").split(",")[0])

update = {
    "update_id": int(time.time()) % 1_000_000,
    "message": {
        "message_id": 1,
        "date": int(time.time()),
        "chat": {"id": CHAT, "type": "private"},
        "from": {"id": CHAT, "is_bot": False, "first_name": "Aldi"},
        "text": "/help",
    },
}

with httpx.Client(timeout=30) as client:
    response = client.post(
        f"{BASE}/api/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.telegram.webhook_secret},
    )
    print("webhook", response.status_code, response.text[:120])
