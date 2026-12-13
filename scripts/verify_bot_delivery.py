"""Send one real message and one synthetic webhook update through the live service."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

BASE = "https://niaga-omniclip.43.173.53.207.sslip.io"
token = settings.telegram.bot_token
chat_id = int((settings.telegram.allowed_chat_ids or "0").split(",")[0])

with httpx.Client(timeout=30) as client:
    direct = client.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": "OmniClip: uji koneksi bot (abaikan pesan ini)."},
    ).json()
    print("direct sendMessage ok:", direct.get("ok"), direct.get("description") or "")

    update = {
        "update_id": int(time.time() * 1000) % 2_000_000_000,
        "message": {
            "message_id": 1,
            "date": int(time.time()),
            "chat": {"id": chat_id, "type": "private", "first_name": "Aldi"},
            "from": {"id": chat_id, "is_bot": False, "first_name": "Aldi"},
            "text": "/help",
        },
    }
    hook = client.post(
        f"{BASE}/api/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.telegram.webhook_secret},
    )
    print("webhook /help:", hook.status_code, hook.text[:120])
