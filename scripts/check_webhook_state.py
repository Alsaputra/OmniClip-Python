"""Check what Telegram's webhook actually received from the live chat."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

with httpx.Client(timeout=30) as client:
    info = client.get(f"https://api.telegram.org/bot{settings.telegram.bot_token}/getWebhookInfo").json()
    result = info.get("result") or {}
    print("url:", result.get("url"))
    print("pending:", result.get("pending_update_count"))
    print("last error:", result.get("last_error_message"))
    print("allowed chat ids:", settings.telegram.allowed_chat_ids)
    try:
        me = client.get(f"https://api.telegram.org/bot{settings.telegram.bot_token}/getMe").json()
        print("bot:", (me.get("result") or {}).get("username"))
    except httpx.HTTPError as exc:
        print("getMe failed:", exc)
