"""Drive a real Telegram update through the live webhook, then report what n8n did."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import n8n  # noqa: E402
from omniclip.config import settings  # noqa: E402

BASE = "https://niaga-omniclip.43.173.53.207.sslip.io"
CHAT = int((settings.telegram.allowed_chat_ids or "0").split(",")[0])
TEXT = sys.argv[1] if len(sys.argv) > 1 else "trend gaming"

update = {
    "update_id": int(time.time() * 1000) % 2_000_000_000,
    "message": {
        "message_id": 1,
        "date": int(time.time()),
        "chat": {"id": CHAT, "type": "private", "first_name": "Aldi"},
        "from": {"id": CHAT, "is_bot": False, "first_name": "Aldi"},
        "text": TEXT,
    },
}

with httpx.Client(timeout=60) as client:
    response = client.post(
        f"{BASE}/api/telegram/webhook",
        json=update,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.telegram.webhook_secret},
    )
    print(f"webhook ({TEXT!r}):", response.status_code, response.text[:120])

time.sleep(20)

executions = n8n.get_executions(limit=3)
for execution in executions:
    print("execution:", execution.get("id"), execution.get("status"), execution.get("mode"))
