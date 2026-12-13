"""Video source normalisation, ported from App\\Services\\VideoSourceResolver."""
from __future__ import annotations

import re
from pathlib import Path


class VideoSourceError(RuntimeError):
    pass


def is_google_drive_file(source: str) -> bool:
    return bool(
        re.match(r"^https?://(?:drive|docs)\.google\.com/", source, re.IGNORECASE)
        or re.match(r"^https?://drive\.usercontent\.google\.com/", source, re.IGNORECASE)
    )


def is_google_drive_folder(source: str) -> bool:
    return bool(re.match(r"^https?://drive\.google\.com/drive/(?:u/\d+/)?folders/", source, re.IGNORECASE))


def extract_google_drive_id(source: str) -> str | None:
    patterns = [
        r"/file/d/([a-zA-Z0-9_-]{10,})",
        r"/document/d/([a-zA-Z0-9_-]{10,})",
        r"/spreadsheets/d/([a-zA-Z0-9_-]{10,})",
        r"[?&]id=([a-zA-Z0-9_-]{10,})",
    ]
    for pattern in patterns:
        match = re.search(pattern, source)
        if match:
            return match.group(1)
    return None


def normalize_dropbox_url(source: str) -> str:
    if "dl=1" in source:
        return source
    if "dl=0" in source:
        return source.replace("dl=0", "dl=1")
    return source + ("&" if "?" in source else "?") + "dl=1"


def normalize(source: str) -> str:
    source = (source or "").strip()
    if source == "" or Path(source).is_file():
        return source
    if not re.match(r"^https?://", source, re.IGNORECASE):
        return source
    if is_google_drive_folder(source):
        raise VideoSourceError("Link Google Drive berupa folder belum didukung. Bagikan file tunggal, bukan folder.")
    if is_google_drive_file(source):
        file_id = extract_google_drive_id(source)
        if file_id is None:
            raise VideoSourceError(
                "Link Google Drive tidak dikenali. Gunakan link file seperti https://drive.google.com/file/d/FILE_ID/view."
            )
        return f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    if "dropbox.com" in source:
        return normalize_dropbox_url(source)
    return source
