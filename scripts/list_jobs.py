"""Print recent job rows and worker activity, without dumping transcripts."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import db  # noqa: E402

db.init_db()
rows = db.list_video_jobs(limit=12) if hasattr(db, "list_video_jobs") else []
if not rows:
    import sqlite3

    with sqlite3.connect(db.DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute(
            "SELECT id, status, video_url, viral_score, clip_path, created_at, updated_at "
            "FROM video_jobs ORDER BY id DESC LIMIT 12"
        )]
for row in rows:
    print(row)
