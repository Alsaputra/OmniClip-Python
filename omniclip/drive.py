"""Google Drive upload using a long-lived refresh token."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx

from .config import settings
from .utils import safe_filename

log = logging.getLogger("omniclip.drive")
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"


def is_configured() -> bool:
    return bool(settings.drive_refresh_token and settings.drive_client_id and settings.drive_client_secret)


def _access_token() -> str | None:
    if not is_configured():
        return None
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "client_id": settings.drive_client_id,
                "client_secret": settings.drive_client_secret,
                "refresh_token": settings.drive_refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        if response.status_code >= 300:
            log.error("drive token refresh failed: %s", response.text[:300])
            return None
        return response.json().get("access_token")
    except httpx.HTTPError as exc:
        log.error("drive token refresh exception: %s", exc)
        return None


def upload_clip(path: str | Path, job: dict[str, Any]) -> str | None:
    file_path = Path(path)
    token = _access_token()
    if not token or not file_path.is_file():
        return None

    title = safe_filename(str(job.get("title") or "Klip"))
    name = f"OmniClip - {title} #{job.get('id')}.mp4"
    metadata: dict[str, Any] = {"name": name, "mimeType": "video/mp4"}
    if settings.drive_folder_id:
        metadata["parents"] = [settings.drive_folder_id]

    size = file_path.stat().st_size
    try:
        session = httpx.post(
            "https://www.googleapis.com/upload/drive/v3/files",
            params={"uploadType": "resumable", "fields": "id,webViewLink"},
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"},
            content=json.dumps(metadata),
            timeout=60,
        )
        if session.status_code >= 300:
            log.error("drive session failed: %s", session.text[:300])
            return None
        session_uri = session.headers.get("location")
        if not session_uri:
            return None

        with file_path.open("rb") as handle:
            upload = httpx.put(
                session_uri,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                },
                content=handle,
                timeout=1800,
            )
        if upload.status_code >= 300:
            log.error("drive upload failed: %s", upload.text[:300])
            return None

        file_id = (upload.json() or {}).get("id")
        if not file_id:
            return None

        httpx.post(
            f"{DRIVE_FILES}/{file_id}/permissions",
            headers={"Authorization": f"Bearer {token}"},
            json={"role": "reader", "type": "anyone"},
            timeout=30,
        )
        return f"https://drive.google.com/file/d/{file_id}/view"
    except httpx.HTTPError as exc:
        log.error("drive upload exception: %s", exc)
        return None
