"""End-to-end render from a real YouTube URL through the deployed pipeline."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import db, render  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

URL = sys.argv[1] if len(sys.argv) > 1 else "https://www.youtube.com/watch?v=iG9CE55wbtY"


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            settings.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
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
    db.init_db()
    words = [
        {"text": word, "start_ms": index * 400, "end_ms": index * 400 + 380}
        for index, word in enumerate(
            ["ini", "adalah", "uji", "klip", "dari", "youtube", "dengan", "subtitle", "terbakar"] * 4
        )
    ]
    job = db.create_video_job(
        video_url=URL,
        content_type="podcast",
        title="YouTube Render Smoke Test",
        start_time="00:22:45.000",
        end_time="00:22:55.000",
        viral_score=84,
        viral_hooks_json={"caption_post": "Uji render dari YouTube.", "hashtags": ["#uji"]},
        transcript_json=words,
        status="approved",
    )
    job_id = int(job["id"])
    print("job id:", job_id, "source:", URL)

    result = render.render_clip(job_id)
    print("render result:", result)
    clip = CLIPS_DIR / f"clip_{job_id}.mp4"
    if not clip.is_file():
        print("FAIL: clip file missing")
        return 1
    info = probe(clip)
    print("probe:", info)
    stored = db.get_video_job(job_id)
    print("stored:", stored["status"], stored["clip_path"])
    if stored["status"] != "completed" or info["width"] != 1080 or info["height"] != 1920:
        print("FAIL: render did not produce a completed vertical clip")
        return 1
    print("PASS: YouTube -> yt-dlp download -> render -> vertical clip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
