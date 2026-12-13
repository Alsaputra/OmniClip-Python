"""Reproduce stage 1 then inspect the intermediate for audio, exactly as render does."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import render  # noqa: E402
from omniclip.config import CLIPS_DIR, settings  # noqa: E402

SOURCE = "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/360/Big_Buck_Bunny_360_10s_1MB.mp4"
raw = CLIPS_DIR / "dbg_raw.mp4"
cut = CLIPS_DIR / "dbg_cut.mp4"

subprocess.run(
    [settings.ytdlp_bin, "--no-warnings", "--force-ipv4", "-o", str(raw), "--force-overwrites", SOURCE],
    check=True, capture_output=True,
)

stage1 = [
    settings.ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
    "-ss", "0.500", "-t", "5.000", "-i", str(raw),
    "-filter_complex", render.build_filter_complex("podcast", None, "9:16"),
    "-map", "[v]", "-map", "0:a?",
    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
    str(cut),
]
result = subprocess.run(stage1, capture_output=True, text=True)
print("stage1 rc:", result.returncode, (result.stderr or "")[-300:])
probe = subprocess.run(
    [settings.ffprobe_bin, "-v", "error", "-show_entries", "stream=index,codec_type", "-of", "csv=p=0", str(cut)],
    capture_output=True, text=True,
)
print("streams in cut:", probe.stdout.strip().replace("\n", " | "))
