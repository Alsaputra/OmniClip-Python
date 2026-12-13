"""Debug the keep-segment concat step in isolation."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import render  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

source = CLIPS_DIR / "dbg_source.mp4"
subprocess.run(
    [
        settings.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source),
    ],
    check=True,
)

ranges = [(0.0, 3.0), (3.6, 5.0)]
filter_complex = render.build_keep_segments_filter(ranges)
print("filter:", filter_complex)
out = CLIPS_DIR / "dbg_kept.mp4"
cmd = [
    settings.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
    "-i", str(source),
    "-filter_complex", filter_complex,
    "-map", "[vout]", "-map", "[aout]",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", str(out),
]
result = subprocess.run(cmd, capture_output=True, text=True)
print("rc:", result.returncode)
print("stderr:", (result.stderr or "")[-800:])
if out.is_file():
    print("output:", out.stat().st_size, "bytes")
    probe = subprocess.run(
        [settings.ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        capture_output=True, text=True,
    )
    print("duration:", probe.stdout.strip())
