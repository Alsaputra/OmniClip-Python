"""Report whether the configured Telegram chat can receive messages."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

token = settings.telegram.bot_token
ids = [part.strip() for part in (settings.telegram.allowed_chat_ids or "").split(",") if part.strip()]

with httpx.Client(timeout=20) as client:
    me = client.get(f"https://api.telegram.org/bot{token}/getMe").json()
    print("bot:", (me.get("result") or {}).get("username"), "ok:", me.get("ok"))
    for chat_id in ids:
        info = client.get(
            f"https://api.telegram.org/bot{token}/getChat", params={"chat_id": chat_id}
        ).json()
        if info.get("ok"):
            result = info.get("result") or {}
            label = (
                result.get("username")
                or result.get("title")
                or " ".join(
                    str(part)
                    for part in (result.get("first_name"), result.get("last_name"))
                    if part
                )
            )
            print(f"chat {chat_id}: ok type={result.get('type')} label={label}")
        else:
            print(f"chat {chat_id}: FAILED {info.get('error_code')} {info.get('description')}")
