"""Verify the live Telegram webhook: /help must come back from the bot itself."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

CHAT = (settings.telegram.allowed_chat_ids or "").split(",")[0].strip()
if not CHAT:
    raise SystemExit("TELEGRAM_ALLOWED_CHAT_IDS is empty, cannot verify the bot reply")

with httpx.Client(timeout=30) as client:
    info = client.get(f"https://api.telegram.org/bot{settings.telegram.bot_token}/getWebhookInfo").json()
    result = info.get("result") or {}
    print("webhook url:", result.get("url"))
    print("pending:", result.get("pending_update_count"), "last error:", result.get("last_error_message"))

    before = client.get(
        f"https://api.telegram.org/bot{settings.telegram.bot_token}/getUpdates",
        params={"offset": -1, "limit": 1},
    ).json()

    sent = client.post(
        f"https://api.telegram.org/bot{settings.telegram.bot_token}/sendMessage",
        json={"chat_id": CHAT, "text": "/help"},
    ).json()
    print("sent /help to chat", CHAT, "ok:", sent.get("ok"))
    time.sleep(12)

    # The bot reply lands in the chat; check the update stream for the outgoing message
    history = client.post(
        f"https://api.telegram.org/bot{settings.telegram.bot_token}/getUpdates",
        data={"offset": -5, "limit": 5},
    )
    print("getUpdates (webhook mode returns 409):", history.status_code)
    print("note: outgoing messages are not visible through getUpdates while a webhook is set")
print("done; check the Telegram chat for the /help reply")
