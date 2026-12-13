"""Telegram Bot API client, ported from App\\Services\\TelegramService."""
from __future__ import annotations

import html
import logging
import re
from pathlib import Path

import httpx

from . import cache, db
from .config import settings

log = logging.getLogger("omniclip.telegram")
API = "https://api.telegram.org"
CACHE_CHAT_KEY = "telegram_last_chat_id"


def _token() -> str:
    return settings.telegram.bot_token


def get_chat_id(chat_id: str | None = None) -> str | None:
    if chat_id:
        return str(chat_id)
    configured = settings.telegram.chat_id
    if configured:
        return configured
    try:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT message FROM agent_logs WHERE action = 'telegram_chat_id' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row and row["message"]:
                return str(row["message"])
            row = conn.execute(
                "SELECT message FROM agent_logs WHERE message LIKE '%chat_id:%' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row and row["message"]:
                match = re.search(r"chat_id:\s*([0-9\-]+)", row["message"])
                if match:
                    return match.group(1)
    except Exception as exc:  # noqa: BLE001 - DB is best effort
        log.warning("get_chat_id database lookup failed: %s", exc)

    cached = cache.get(CACHE_CHAT_KEY)
    return str(cached) if cached else None


def set_chat_id(chat_id: str | int) -> None:
    chat_id = str(chat_id)
    cache.set(CACHE_CHAT_KEY, chat_id, ttl_seconds=30 * 86400)
    try:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM agent_logs WHERE agent_name = 'Omni' AND action = 'telegram_chat_id' LIMIT 1"
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE agent_logs SET message = ?, updated_at = ? WHERE id = ?",
                    (chat_id, db.now_iso(), row["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO agent_logs (agent_name, action, message, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    ("Omni", "telegram_chat_id", chat_id, db.now_iso(), db.now_iso()),
                )
    except Exception as exc:  # noqa: BLE001
        log.warning("set_chat_id persist failed: %s", exc)


def send_message(text: str, chat_id: str | None = None, reply_markup: dict | None = None,
                 parse_mode: str | None = None) -> bool:
    target = get_chat_id(chat_id)
    token = _token()
    if not target or not token:
        log.warning("send_message skipped, missing token or chat_id")
        return False
    payload: dict = {"chat_id": target, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    if parse_mode:
        payload["parse_mode"] = parse_mode
    try:
        response = httpx.post(f"{API}/bot{token}/sendMessage", json=payload, timeout=15)
        if response.status_code >= 300:
            log.error("sendMessage failed (%s): %s", response.status_code, response.text[:300])
            return False
        return True
    except httpx.HTTPError as exc:
        log.error("sendMessage exception: %s", exc)
        return False


def send_video(path: str | Path, caption: str = "", chat_id: str | None = None) -> bool:
    target = get_chat_id(chat_id)
    token = _token()
    file_path = Path(path)
    if not target or not token or not file_path.is_file():
        log.warning("send_video skipped (missing token, chat_id or file)")
        return False
    if len(caption) > 1024:
        caption = caption[:1020] + "..."
    try:
        with file_path.open("rb") as handle:
            files = {"video": (file_path.name, handle, "video/mp4")}
            data = {"chat_id": target, "caption": caption, "supports_streaming": "true"}
            response = httpx.post(
                f"{API}/bot{token}/sendVideo",
                data=data,
                files=files,
                timeout=300,
            )
        if response.status_code >= 300:
            log.error("sendVideo failed (%s): %s", response.status_code, response.text[:300])
            return False
        return True
    except httpx.HTTPError as exc:
        log.error("sendVideo exception: %s", exc)
        return False


def answer_callback_query(callback_query_id: str, text: str = "") -> bool:
    token = _token()
    if not token or not callback_query_id:
        return False
    try:
        response = httpx.post(
            f"{API}/bot{token}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text[:200]},
            timeout=10,
        )
        return response.status_code < 300
    except httpx.HTTPError as exc:
        log.error("answerCallbackQuery exception: %s", exc)
        return False


def download_file(file_id: str, storage_path: str) -> str | None:
    token = _token()
    if not token or not file_id:
        return None
    try:
        info = httpx.get(f"{API}/bot{token}/getFile", params={"file_id": file_id}, timeout=20)
        if info.status_code >= 300:
            log.error("getFile failed: %s", info.text[:300])
            return None
        remote_path = (info.json().get("result") or {}).get("file_path") or ""
        if not remote_path:
            return None
        download = httpx.get(f"{API}/file/bot{token}/{remote_path}", timeout=180)
        if download.status_code >= 300:
            log.error("file download failed: %s", download.text[:300])
            return None
        target = Path(storage_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(download.content)
        return str(target)
    except httpx.HTTPError as exc:
        log.error("downloadFile exception: %s", exc)
        return None


def escape(text: str) -> str:
    return html.escape(text or "", quote=True)
