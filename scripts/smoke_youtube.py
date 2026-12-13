"""End-to-end analyze smoke test against real YouTube videos.

Downloads subtitles with yt-dlp, runs the full analyze() pipeline (real AI),
stubs Telegram, then prints the created clip rows.

Usage: python scripts/smoke_youtube.py [video_url ...]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import analyze, db, telegram  # noqa: E402
from omniclip.subtitles import extract_subtitles_from_url  # noqa: E402

CANDIDATES = [
    "https://www.youtube.com/watch?v=7bHqP8J3bUg",
    "https://www.youtube.com/watch?v=Q9pN0Z2BK5I",
    "https://www.youtube.com/watch?v=jNQXAC9IVRw",
]


def main() -> int:
    urls = sys.argv[1:] or CANDIDATES
    db.init_db()

    messages: list[str] = []
    telegram.send_message = lambda text, chat_id=None, reply_markup=None, parse_mode=None: messages.append(text) or True  # type: ignore[assignment]

    working: str | None = None
    for url in urls:
        print(f"probing subtitles for {url}")
        raw = extract_subtitles_from_url(url)
        if raw:
            print(f"  subtitles found ({len(raw)} bytes)")
            working = url
            break
        print("  no subtitles")

    if working is None:
        print("no candidate produced subtitles (likely blocked or no captions)")
        return 2

    created = analyze.analyze(working, chat_id=None, content_type="podcast", subtitle_language="id")
    print("created job ids:", created)
    for message in messages:
        print("telegram:", message[:300].replace("\n", " | "))
    if not created:
        return 1

    for job_id in created:
        job = db.get_video_job(job_id)
        assert job is not None
        print(
            f"job #{job_id}: status={job['status']} range={job['start_time']}-{job['end_time']} "
            f"score={job['viral_score']} keep={len(job['keep_segments'] or [])} words="
            f"{len(job['transcript_json'] or []) if isinstance(job['transcript_json'], list) else 'n/a'}"
        )
    print("PASS: analyze pipeline created clips from a real YouTube source")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
