"""SQLite persistence for video_jobs, campaigns and agent_logs.

Schema mirrors the Laravel migrations in database/migrations.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import DATA_DIR

DB_PATH = Path(DATA_DIR / "omniclip.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    source_video_url TEXT,
    video_path TEXT,
    brief_url TEXT,
    brief_text TEXT,
    rules TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS video_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE SET NULL,
    video_url TEXT NOT NULL DEFAULT '',
    title TEXT,
    kategori_emosi TEXT,
    content_type TEXT NOT NULL DEFAULT 'podcast',
    status TEXT NOT NULL DEFAULT 'pending',
    start_time TEXT,
    end_time TEXT,
    hook_start_time TEXT,
    hook_end_time TEXT,
    body_start_time TEXT,
    body_end_time TEXT,
    start_phrase TEXT,
    end_phrase TEXT,
    viral_percentage INTEGER,
    viral_score INTEGER,
    clip_path TEXT,
    drive_url TEXT,
    transcript_json TEXT,
    viral_hooks_json TEXT,
    hook_v2_segments TEXT,
    keep_segments TEXT,
    typography_highlights TEXT,
    aspect_ratio TEXT,
    subtitle_language TEXT,
    brief_compliance TEXT,
    published_at TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_name TEXT NOT NULL,
    action TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);
"""

JSON_COLUMNS = (
    "transcript_json",
    "viral_hooks_json",
    "hook_v2_segments",
    "keep_segments",
    "typography_highlights",
    "brief_compliance",
)
INT_COLUMNS = ("viral_percentage", "viral_score")


def now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


def _decode_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    for column in JSON_COLUMNS:
        if data.get(column) in (None, ""):
            data[column] = None
            continue
        try:
            data[column] = json.loads(data[column])
        except (TypeError, json.JSONDecodeError):
            data[column] = None
    return data


def _encode_value(key: str, value: Any) -> Any:
    if key in JSON_COLUMNS and value is not None and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if key in JSON_COLUMNS and isinstance(value, str):
        return value
    return value


def create_video_job(**fields: Any) -> dict[str, Any]:
    fields.setdefault("created_at", now_iso())
    fields["updated_at"] = now_iso()
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    values = [_encode_value(key, value) for key, value in fields.items()]
    with connect() as conn:
        cursor = conn.execute(f"INSERT INTO video_jobs ({columns}) VALUES ({placeholders})", values)
        job_id = int(cursor.lastrowid)
    job = get_video_job(job_id)
    assert job is not None
    return job


def update_video_job(job_id: int, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = [_encode_value(key, value) for key, value in fields.items()]
    values.append(job_id)
    with connect() as conn:
        conn.execute(f"UPDATE video_jobs SET {assignments} WHERE id = ?", values)


def get_video_job(job_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM video_jobs WHERE id = ?", (job_id,)).fetchone()
    return _decode_row(row) if row else None


def list_video_jobs(limit: int = 5, status: str | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM video_jobs"
    params: list[Any] = []
    if status:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [_decode_row(row) for row in rows]


def create_campaign(**fields: Any) -> dict[str, Any]:
    fields.setdefault("status", "active")
    fields.setdefault("created_at", now_iso())
    fields["updated_at"] = now_iso()
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    values = [json.dumps(v, ensure_ascii=False) if key == "rules" and v is not None else v for key, v in fields.items()]
    with connect() as conn:
        cursor = conn.execute(f"INSERT INTO campaigns ({columns}) VALUES ({placeholders})", values)
        campaign_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    data = dict(row)
    if data.get("rules"):
        data["rules"] = json.loads(data["rules"])
    return data


def get_campaign(campaign_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if not row:
        return None
    data = dict(row)
    if data.get("rules"):
        data["rules"] = json.loads(data["rules"])
    return data


def log_agent(agent_name: str, action: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO agent_logs (agent_name, action, message, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (agent_name, action, message, now_iso(), now_iso()),
        )
