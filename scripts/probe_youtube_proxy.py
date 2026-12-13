"""Probe YouTube through the local WARP SOCKS proxy."""
from __future__ import annotations

import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
PROXIES = ["socks5h://127.0.0.1:40000", "socks5://127.0.0.1:40000", None]
FORMAT = "%(id)s|%(subtitles.keys)s|%(automatic_captions.keys)s"

for proxy in PROXIES:
    cmd = [YTDLP, "--skip-download", "--no-warnings", "--socket-timeout", "25", "--print", FORMAT]
    if proxy:
        cmd += ["--proxy", proxy]
    cmd.append(URL)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    out = (result.stdout or "").strip().replace("\n", " | ")[:200]
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:160]
    print(f"{str(proxy):32} rc={result.returncode} out={out or '-'} err={err}")
