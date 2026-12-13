"""Shared helpers: timestamps, subprocess, text cleanup, formatting."""
from __future__ import annotations

import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any


def parse_time_to_milliseconds(value: str | int | float) -> int:
    if isinstance(value, (int, float)):
        return int(round(float(value) * 1000))
    text = str(value).strip()
    if not text:
        return 0
    try:
        return int(round(float(text) * 1000))
    except ValueError:
        pass
    match = re.match(r"^(?:(\d+):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?$", text)
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    fraction = (match.group(4) or "").ljust(3, "0")[:3] or "000"
    millis = int(fraction)
    return (hours * 3600 + minutes * 60 + seconds) * 1000 + millis


def milliseconds_to_time_format(ms: int) -> str:
    ms = max(0, int(ms))
    total_seconds = ms // 1000
    millis = ms % 1000
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def milliseconds_to_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_seconds = ms // 1000
    centiseconds = (ms % 1000) // 10
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def strip_non_word(text: str) -> str:
    """PHP equivalent of preg_replace('/[^\\p{L}\\p{N}]/u', '', $text)."""
    return "".join(ch for ch in text if ch.isalnum())


def strip_punctuation_keep_spaces(text: str) -> str:
    return "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in text)


def extract_clean_words(phrase: str) -> list[str]:
    cleaned = strip_punctuation_keep_spaces(phrase).lower()
    return [word for word in cleaned.split() if word]


def clean_subtitle_text(raw: str) -> str:
    text = raw.replace("\r", " ").replace("\n", " ").replace("\u200b", " ")
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\[[\w\s]+\]", "", text)
    text = re.sub(r">>\s*", "", text)
    text = re.sub(r"[♪♫♬♩]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def format_bytes(size: int) -> str:
    if size >= 1024 * 1024 * 1024:
        return f"{size / (1024 ** 3):.2f} GB"
    if size >= 1024 * 1024:
        return f"{size / (1024 ** 2):.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.2f} KB"
    return f"{size} B"


def number_id(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def run(cmd: list[str], timeout: int = 600, cwd: str | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=cwd,
        env=env,
        check=False,
    )


def escape_ass_filter_path(path: str | Path) -> str:
    """Quote an ASS path for ffmpeg's filter graph, using forward slashes."""
    return "'" + str(path).replace("\\", "/") + "'"


def safe_filename(name: str, fallback: str = "clip") -> str:
    normalized = unicodedata.normalize("NFKD", name)
    cleaned = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w \-.]+", "", cleaned, flags=re.UNICODE).strip()
    return cleaned or fallback


def ensure_dir(path: str | Path) -> Path:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return target
