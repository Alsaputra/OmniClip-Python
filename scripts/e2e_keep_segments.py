"""Prove the keep-segments branch runs (not the fallback) on a source with audio."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import db, render  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

SRC = Path("/opt/omniclip/data/clips/ks_source.mp4")
SILENT_SRC = Path("/opt/omniclip/data/clips/ks_source_silent.mp4")
case = sys.argv[1] if len(sys.argv) > 1 else "audio"
JOB_START = "00:00:10"
JOB_END = "00:00:20"
KEEP = [
    {"start": "00:00:11", "end": "00:00:14"},
    {"start": "00:00:16", "end": "00:00:19"},
]
EXPECTED = 6.0


def build_source(path: Path, with_audio: bool) -> None:
    path.unlink(missing_ok=True)
    video_input = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30"]
    audio_input = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
    audio_out = ["-c:a", "aac", "-b:a", "128k"]
    subprocess.run(
        [
            settings.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            *video_input,
            *(audio_input if with_audio else []),
            "-t", "30", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            *(audio_out if with_audio else []),
            str(path),
        ],
        check=True, timeout=300,
    )


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            settings.ffprobe_bin, "-v", "error",
            "-show_entries", "stream=codec_type,width,height,codec_name:format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, timeout=120,
    )
    payload = json.loads(result.stdout or "{}")
    streams = payload.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {
        "width": video.get("width"),
        "height": video.get("height"),
        "vcodec": video.get("codec_name"),
        "has_audio": bool(audio),
        "duration": float((payload.get("format") or {}).get("duration") or 0),
    }


def main() -> int:
    db.init_db()
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    with_audio = case == "audio"
    source = SRC if with_audio else SILENT_SRC
    build_source(source, with_audio)
    print("case:", case, "source:", probe(source))

    words = [
        {"text": f"kata{i}", "start_ms": 10_000 + i * 300, "end_ms": 10_000 + i * 300 + 280}
        for i in range(30)
    ]
    job = db.create_video_job(
        video_url=str(source),
        content_type="podcast",
        title="Keep Segments Test",
        start_time=JOB_START,
        end_time=JOB_END,
        viral_score=80,
        viral_hooks_json={"caption_post": "Uji keep segments.", "hashtags": ["#uji"]},
        transcript_json=words,
        keep_segments=KEEP,
        status="approved",
    )
    job_id = int(job["id"])
    print("job id:", job_id)

    result = render.render_clip(job_id)
    print("render result:", result)

    clip = CLIPS_DIR / f"clip_{job_id}.mp4"
    if not clip.is_file():
        print("FAIL: clip missing")
        return 1
    info = probe(clip)
    print("probe:", info)

    ok_dims = info["width"] == 1080 and info["height"] == 1920
    ok_dur = abs(info["duration"] - EXPECTED) < 0.6
    ok_audio = (info["has_audio"] == with_audio)
    kept_leftover = (CLIPS_DIR / f"temp_kept_{job_id}.mp4").is_file()

    if not ok_dims:
        print("FAIL: not vertical 1080x1920")
    if not ok_dur:
        print(f"FAIL: duration {info['duration']:.2f}s, expected ~{EXPECTED}s (fallback would be ~10s)")
    if not ok_audio:
        print(f"FAIL: audio presence {info['has_audio']}, source had audio={with_audio}")
    if kept_leftover:
        print("FAIL: temp_kept_ file not cleaned up")
    if ok_dims and ok_dur and ok_audio and not kept_leftover:
        print(f"PASS: keep-segments concat kept both ranges ({case} source)")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
