"""Local end-to-end render smoke test.

Builds a synthetic 60 s source video, creates a fake video_jobs row with word
timestamps, renders the clip through the real FFmpeg pipeline and verifies the
output with ffprobe. Telegram delivery is stubbed so nothing is sent anywhere.

Usage: python scripts/smoke_render.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import db, render, telegram  # noqa: E402
from omniclip.config import DATA_DIR, settings  # noqa: E402


def build_source(path: Path, seconds: int = 60) -> None:
    cmd = [
        settings.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=25:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-shortest", str(path),
    ]
    subprocess.run(cmd, check=True)


def probe(path: Path) -> dict:
    cmd = [
        settings.ffprobe_bin, "-v", "error", "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of", "json", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def main() -> int:
    db.init_db()
    source = DATA_DIR / "temp" / "smoke_source.mp4"
    source.parent.mkdir(parents=True, exist_ok=True)
    print("building synthetic source...")
    build_source(source)

    words = [
        {
            "text": f"kata{index}",
            "start_ms": index * 400 + 11_000,
            "end_ms": index * 400 + 11_350,
        }
        for index in range(55)
    ]

    job = db.create_video_job(
        video_url=str(source),
        title="Smoke Test Klip",
        content_type="podcast",
        aspect_ratio="9:16",
        subtitle_language="id",
        kategori_emosi="Edukasi",
        start_time="00:00:12",
        end_time="00:00:32",
        body_start_time="00:00:12",
        body_end_time="00:00:32",
        viral_score=88,
        transcript_json=words,
        keep_segments=[{"start": "00:00:13", "end": "00:00:18"}],
        status="waiting_approval",
        viral_hooks_json={"caption_post": "Caption smoke test.", "hashtags": ["uji", "klip"]},
    )
    print(f"job #{job['id']} created")

    sent: dict[str, object] = {}

    def fake_send_video(path, caption, chat_id=None):
        sent["video"] = str(path)
        sent["caption"] = caption
        return True

    def fake_send_message(text, chat_id=None, reply_markup=None, parse_mode=None):
        sent.setdefault("messages", []).append(text)
        return True

    telegram.send_video = fake_send_video  # type: ignore[assignment]
    telegram.send_message = fake_send_message  # type: ignore[assignment]

    result = render.render_clip(int(job["id"]))
    print("render result:", result)
    print("caption sent:", sent.get("caption"))
    print("messages:", sent.get("messages"))

    stored = db.get_video_job(int(job["id"]))
    assert stored is not None
    print("stored status:", stored["status"], "clip_path:", stored["clip_path"])
    if result is None or stored["status"] != "completed":
        return 1

    clip = Path(result["clip_path"])
    if not clip.is_file():
        clip = DATA_DIR / str(stored["clip_path"])
    info = probe(clip)
    stream = next(item for item in info["streams"] if item["codec_type"] == "video")
    print("probe:", json.dumps({"duration": info["format"]["duration"], "size": info["format"]["size"],
                                "width": stream["width"], "height": stream["height"],
                                "codec": stream["codec_name"]}))
    assert stream["width"] == 1080 and stream["height"] == 1920, "expected 9:16 vertical output"
    assert float(info["format"]["duration"]) > 3.0, "rendered clip too short"
    print("PASS: rendered vertical clip with burned subtitles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
