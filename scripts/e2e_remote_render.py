"""End-to-end render on a public MP4 source: analyze substitutes -> render -> probe.

YouTube blocks datacenter IPs on this host, so the render pipeline is exercised
with a direct video URL (the same code path the Drive / upload sources use).
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import db, render  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

SOURCE = "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/360/Big_Buck_Bunny_360_10s_1MB.mp4"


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
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    words = [
        {"text": token, "start_ms": index * 320, "end_ms": index * 320 + 300}
        for index, token in enumerate(
            ["Big", "Buck", "Bunny", "belajar", "bisnis", "modal", "kecil", "tetap", "bisa", "jalan"] * 3
        )
    ]
    job = db.create_video_job(
        video_url=SOURCE,
        content_type="podcast",
        title="Render Smoke Test",
        start_time="00:00:01.000",
        end_time="00:00:06.000",
        viral_score=91,
        viral_hooks_json={"caption_post": "Uji render tanpa YouTube.", "hashtags": ["#uji", "#render"]},
        transcript_json=words,
        status="approved",
        keep_segments=[{"start": "00:00:01.000", "end": "00:00:04.000"},
                       {"start": "00:00:04.600", "end": "00:00:06.000"}],
    )
    job_id = int(job["id"])
    print("job id:", job_id, "created:", now)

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
    if stored["status"] != "completed":
        print("FAIL: job not completed")
        return 1
    if info["width"] != 1080 or info["height"] != 1920:
        print("FAIL: unexpected dimensions")
        return 1
    print("PASS: remote MP4 -> render -> vertical clip with burned subtitles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
