"""Probe yt-dlp yt metadata after Deno install."""
from __future__ import annotations

import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
FORMAT = "%(id)s|%(subtitles.keys)s|%(automatic_captions.keys)s"

cmd = [YTDLP, "--skip-download", "--no-warnings", "--socket-timeout", "20", "--print", FORMAT, URL]
result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
print("rc", result.returncode)
print("out", (result.stdout or "").strip()[:300])
print("err", (result.stderr or "").strip()[-300:])
