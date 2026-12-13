"""Forward Telegram updates that OmniClip did not handle to n8n.

The single Telegram webhook stays pointed at this service. Updates the campaign
flow declines (YouTube links, "hunt ..." commands, general chat) are POSTed to an
n8n Webhook node so the old automation keeps working after the PHP app retired.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import settings

log = logging.getLogger("omniclip.n8n_forward")


def is_configured() -> bool:
    return bool((getattr(settings, "n8n_forward_url", "") or "").strip())


def forward_update(update: dict[str, Any]) -> bool:
    """POST the raw update to n8n. Returns True when n8n accepted it."""
    url = (getattr(settings, "n8n_forward_url", "") or "").strip()
    if not url:
        return False

    headers = {"Accept": "application/json"}
    secret = (getattr(settings, "n8n_forward_secret", "") or "").strip()
    if secret:
        headers["X-Omniclip-Secret"] = secret

    try:
        response = httpx.post(url, json=update, headers=headers, timeout=20)
    except httpx.HTTPError as exc:
        log.error("n8n forward failed: %s", exc)
        return False

    if response.status_code >= 300:
        log.warning(
            "n8n forward rejected (%s): %s", response.status_code, response.text[:200]
        )
        return False

    return True
