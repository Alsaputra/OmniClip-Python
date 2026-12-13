"""Capture the exact ffmpeg error yt-dlp hits when downloading a section."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
BASE = [
    YTDLP, "--force-ipv4", "--verbose", "--no-warnings", "--socket-timeout", "20",
    "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
    "--download-sections", "*00:14:03-00:14:33",
    "--force-overwrites", "-o", "/tmp/probe2_%(id)s.%(ext)s",
]

env = dict(os.environ)
env.update({"HTTP_PROXY": "http://127.0.0.1:8118", "HTTPS_PROXY": "http://127.0.0.1:8118"})
cmd = BASE[:2] + ["--proxy", "http://127.0.0.1:8118"] + BASE[2:] + [URL]
result = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=env)
print("rc", result.returncode)
lines = (result.stderr or "").splitlines()
interesting = [l for l in lines if "ffmpeg" in l.lower() or "403" in l or "ERROR" in l or "Requested" in l]
print("\n".join(interesting[:40])[:4000])
