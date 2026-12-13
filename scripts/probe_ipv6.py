"""Test whether the IPv6 binding (--force-ipv4) is what breaks googlevideo."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
OUT = "/tmp/ip_%(id)s.%(ext)s"

CASES = {
    "socks_no_forceipv4": ["--proxy", "socks5h://127.0.0.1:40000"],
    "socks_forceipv6": ["--proxy", "socks5h://127.0.0.1:40000", "--force-ipv6"],
    "http_no_forceipv4": ["--proxy", "http://127.0.0.1:8118"],
}

for name, extra in CASES.items():
    cmd = [
        YTDLP, "--no-warnings", "--socket-timeout", "20", "--retries", "1",
        "--downloader", "native",
        *extra,
        "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[height<=480]/best",
        "--download-sections", "*00:22:45-00:23:00",
        "-o", OUT, "--force-overwrites", URL,
    ]
    env = dict(os.environ)
    env.update({"HTTP_PROXY": "http://127.0.0.1:8118", "HTTPS_PROXY": "http://127.0.0.1:8118"})
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=env)
    files = []
    for entry in os.listdir("/tmp"):
        if entry.startswith("ip_"):
            path = "/tmp/" + entry
            files.append(f"{entry}:{os.path.getsize(path)}B")
            os.remove(path)
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:140]
    print(f"{name:22} rc={result.returncode} files={','.join(files) or '-'} err={err}")
