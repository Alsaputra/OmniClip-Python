"""Try yt-dlp YouTube player clients to find one that is not bot-gated."""
from __future__ import annotations

import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
CLIENTS = ["default", "tv", "web_safari", "mweb", "android_vr", "ios", "tv_embedded", "web_embedded"]

for client in CLIENTS:
    cmd = [
        YTDLP, "--skip-download", "--no-warnings", "--socket-timeout", "15", "--retries", "1",
        "--print", "%(id)s|%(subtitles.keys)s|%(automatic_captions.keys)s",
    ]
    if client != "default":
        cmd += ["--extractor-args", f"youtube:player_client={client}"]
    cmd.append(URL)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        out = (result.stdout or "").strip().replace("\n", " | ")[:160]
        err = (result.stderr or "").strip().splitlines()[-1:] or [""]
        print(f"{client:14} rc={result.returncode} out={out or '-'} err={err[0][:120]}")
    except subprocess.TimeoutExpired:
        print(f"{client:14} timeout")
