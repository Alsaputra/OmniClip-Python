"""Find a yt-dlp player client that can actually download a 20 s section."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
OUT = "/tmp/pc_probe_%(id)s.%(ext)s"

CLIENTS = [
    "android",
    "android_vr",
    "ios",
    "tv",
    "tv_simply",
    "web_safari",
    "mweb",
    "android,web_safari",
    "tv_simply,android",
]

env = dict(os.environ)
env.update({"HTTP_PROXY": "http://127.0.0.1:8118", "HTTPS_PROXY": "http://127.0.0.1:8118"})

for client in CLIENTS:
    cmd = [
        YTDLP, "--proxy", "http://127.0.0.1:8118", "--force-ipv4", "--no-warnings",
        "--socket-timeout", "20", "--retries", "1",
        "--extractor-args", f"youtube:player_client={client}",
        "-f", "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]/best",
        "--download-sections", "*00:22:45-00:23:05",
        "-o", OUT, "--force-overwrites", URL,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env)
    produced = sorted(p for p in os.listdir("/tmp") if p.startswith("pc_probe_"))
    size = ""
    for name in produced:
        path = "/tmp/" + name
        size += f"{name}:{os.path.getsize(path)}B "
        os.remove(path)
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:120]
    print(f"{client:22} rc={result.returncode} files={size or '-'} err={err}")
