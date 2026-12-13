"""Verify the Python service and n8n are wired together, without touching Telegram."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import n8n, n8n_forward  # noqa: E402
from omniclip.config import settings  # noqa: E402

print("forward configured:", n8n_forward.is_configured())
print("forward url:", settings.n8n_forward_url)
print("forward chat ids:", settings.n8n_forward_chat_ids)
print("n8n api configured:", n8n.is_configured())

workflows = n8n.get_workflows()
print("workflows via public API:", [(w.get("id"), w.get("name"), w.get("active")) for w in workflows])

with httpx.Client(timeout=20) as client:
    health = client.get("http://127.0.0.1:9120/health")
    print("omniclip health:", health.status_code, health.text[:60])

    # Fake update from a chat id that is not allowed to reach Telegram, so the
    # forward path is proven without sending a message.
    update = {
        "update_id": 9_100_001,
        "message": {
            "message_id": 1,
            "date": 1_800_000_000,
            "chat": {"id": 42, "type": "private"},
            "from": {"id": 42, "is_bot": False, "first_name": "Probe"},
            "text": "https://www.youtube.com/watch?v=iG9CE55wbtY",
        },
    }
    response = client.post(
        "http://127.0.0.1:9120/api/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.telegram.webhook_secret},
    )
    print("webhook youtube link:", response.status_code, response.text[:90])
