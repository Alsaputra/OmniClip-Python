"""Full end-to-end run on a real YouTube source: analyze -> render -> probe.

Telegram delivery is stubbed so nothing is posted to the live chat. Usage:

    python scripts/e2e_youtube.py [video_url]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import analyze, db, render, telegram  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

DEFAULT_URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            settings.ffprobe_bin, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,codec_name:format=duration,size",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, timeout=120,
    )
    payload = json.loads(result.stdout or "{}")
    stream = (payload.get("streams") or [{}])[0]
    fmt = payload.get("format") or {}
    return {
        "width": stream.get("width"),
        "height": stream.get("height"),
        "codec": stream.get("codec_name"),
        "duration": fmt.get("duration"),
        "size": fmt.get("size"),
    }


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    db.init_db()

    messages: list[str] = []
    telegram.send_message = lambda text, chat_id=None, reply_markup=None, parse_mode=None: messages.append(text) or True  # type: ignore[assignment]
    telegram.send_video = lambda *args, **kwargs: True  # type: ignore[assignment]

    print(f"analyzing {url}")
    created = analyze.analyze(url, chat_id=None, content_type="podcast", subtitle_language="id")
    print("job ids:", created)
    if not created:
        print("FAIL: analyze produced no clips")
        return 1

    job = db.get_video_job(created[0])
    assert job is not None
    print(
        f"job #{job['id']} status={job['status']} score={job['viral_score']} "
        f"range={job['start_time']}-{job['end_time']} keep={len(job['keep_segments'] or [])}"
    )
    print("telegram messages captured:", len(messages))
    for message in messages[:3]:
        print("  ", message[:160].replace("\n", " | "))

    print("rendering job", job["id"])
    result = render.render_clip(job["id"])
    print("render result:", result)

    clip = CLIPS_DIR / f"clip_{job['id']}.mp4"
    if not clip.is_file():
        print("FAIL: clip file missing")
        return 1
    info = probe(clip)
    print("probe:", info)
    if info["height"] != 1920 or info["width"] != 1080:
        print("FAIL: unexpected dimensions")
        return 1
    if float(info["duration"] or 0) <= 1:
        print("FAIL: clip too short")
        return 1
    stored = db.get_video_job(job["id"])
    print("stored status:", stored["status"], "clip_path:", stored["clip_path"])
    print("PASS: YouTube -> analyze -> render produced a vertical clip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
