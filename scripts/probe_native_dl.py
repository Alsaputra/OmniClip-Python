"""Try yt-dlp's native (non-ffmpeg) downloader for a ranged section."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
OUT = "/tmp/dn_%(id)s.%(ext)s"

CASES = {
    "native_section": [
        "--downloader", "native", "--downloader-args", "native:--http-chunk-size 1M",
        "--download-sections", "*00:22:45-00:23:00",
    ],
    "native_full": ["--downloader", "native"],
}

for name, extra in CASES.items():
    cmd = [
        YTDLP, "--proxy", "socks5h://127.0.0.1:40000", "--force-ipv4", "--no-warnings",
        "--socket-timeout", "20", "--retries", "2",
        *extra,
        "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[height<=480]/best",
        "-o", OUT, "--force-overwrites", URL,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    files = []
    for entry in os.listdir("/tmp"):
        if entry.startswith("dn_"):
            path = "/tmp/" + entry
            files.append(f"{entry}:{os.path.getsize(path)}B")
            os.remove(path)
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:140]
    print(f"{name:16} rc={result.returncode} files={','.join(files) or '-'} err={err}")
