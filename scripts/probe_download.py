"""Try downloading a short YouTube section through different proxy setups."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
BASE = [
    YTDLP, "--force-ipv4", "--no-warnings", "--socket-timeout", "20",
    "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
    "--download-sections", "*00:14:03-00:14:33",
    "--force-overwrites", "-o", "/tmp/probe_%(id)s.%(ext)s",
]

CASES: dict[str, tuple[list[str], dict[str, str] | None]] = {
    "socks5h": (["--proxy", "socks5h://127.0.0.1:40000"], None),
    "http-privoxy": (["--proxy", "http://127.0.0.1:8118"], {"HTTP_PROXY": "http://127.0.0.1:8118", "HTTPS_PROXY": "http://127.0.0.1:8118"}),
    "no-proxy": ([], None),
}

for name, (extra, env_extra) in CASES.items():
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    cmd = BASE[:2] + extra + BASE[2:] + [URL]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=env)
    tail = (result.stderr or "").strip().splitlines()[-2:] if result.stderr else []
    size = ""
    for candidate in ("/tmp/probe_iG9CE55wbtY.mp4", "/tmp/probe_iG9CE55wbtY.mkv", "/tmp/probe_iG9CE55wbtY.webm"):
        if os.path.isfile(candidate):
            size = f"{os.path.getsize(candidate)} bytes"
            os.remove(candidate)
            break
    print(f"{name:14} rc={result.returncode} file={size or '-'} err={' / '.join(tail)[:180]}")
