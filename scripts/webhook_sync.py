"""Keep the Telegram webhook pointed at OmniClip.

The webhook URL comes from APP_URL when it is set (the normal case: Caddy in
front of the app with a real certificate). Without APP_URL the daemon falls back
to following a cloudflared quick-tunnel hostname, which changes on every restart.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402

METRICS_URL = "http://127.0.0.1:20241/quicktunnel"
POLL_SECONDS = 300
log = logging.getLogger("omniclip.webhook_sync")


def tunnel_hostname(client: httpx.Client) -> str | None:
    try:
        response = client.get(METRICS_URL, timeout=10)
        response.raise_for_status()
        hostname = (response.json() or {}).get("hostname") or ""
        return hostname.strip() or None
    except (httpx.HTTPError, ValueError) as exc:
        log.debug("cloudflared metrics unavailable: %s", exc)
        return None


def desired_url(client: httpx.Client) -> str | None:
    base = (settings.app_url or "").strip().rstrip("/")
    if base:
        return f"{base}/api/telegram/webhook"
    hostname = tunnel_hostname(client)
    return f"https://{hostname}/api/telegram/webhook" if hostname else None


def current_webhook(client: httpx.Client, token: str) -> dict:
    response = client.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=30)
    response.raise_for_status()
    return (response.json() or {}).get("result") or {}


def set_webhook(client: httpx.Client, token: str, url: str, secret: str) -> dict:
    payload = {
        "url": url,
        "secret_token": secret,
        "allowed_updates": ["message", "callback_query"],
        "drop_pending_updates": False,
        "max_connections": 10,
    }
    response = client.post(
        f"https://api.telegram.org/bot{token}/setWebhook",
        json={key: value for key, value in payload.items() if value != ""},
        timeout=30,
    )
    if response.status_code >= 300:
        log.error("setWebhook rejected: %s %s", response.status_code, response.text[:200])
        return {}
    return response.json()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # httpx logs full URLs at INFO, which would put the bot token in the journal.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = settings.telegram.bot_token
    secret = settings.telegram.webhook_secret
    if not token:
        log.error("TELEGRAM_BOT_TOKEN is empty, nothing to sync")
        return 2

    last_reported_error = ""
    with httpx.Client() as client:
        while True:
            wanted = desired_url(client)
            if wanted:
                try:
                    info = current_webhook(client, token)
                except httpx.HTTPError as exc:
                    log.warning("getWebhookInfo failed: %s", exc)
                    info = {}
                if info.get("url") != wanted:
                    result = set_webhook(client, token, wanted, secret)
                    log.info("webhook set to %s (ok=%s)", wanted, result.get("ok"))
                else:
                    error = info.get("last_error_message") or ""
                    if error and error != last_reported_error:
                        log.warning("Telegram reports webhook error: %s", error)
                        last_reported_error = error
                    elif not error:
                        last_reported_error = ""
            else:
                log.warning("APP_URL is empty and no tunnel hostname yet")
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
