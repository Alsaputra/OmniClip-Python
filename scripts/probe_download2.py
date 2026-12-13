"""Test plain (non-sectioned) downloads per client via WARP proxy."""
from __future__ import annotations

import os
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"
OUT = "/tmp/pd_probe_%(id)s.%(ext)s"

CASES = {
    "android_vr_section_socks": ["--proxy", "socks5h://127.0.0.1:40000", "--extractor-args", "youtube:player_client=android_vr",
                                 "--download-sections", "*00:22:45-00:23:00"],
    "android_vr_section_http": ["--proxy", "http://127.0.0.1:8118", "--extractor-args", "youtube:player_client=android_vr",
                                "--download-sections", "*00:22:45-00:23:00"],
    "android_vr_full_native": ["--proxy", "socks5h://127.0.0.1:40000", "--extractor-args", "youtube:player_client=android_vr",
                               "--downloader", "native"],
}

for name, extra in CASES.items():
    cmd = [
        YTDLP, "--force-ipv4", "--no-warnings", "--socket-timeout", "20", "--retries", "1",
        *extra,
        "-f", "bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360]/best",
        "-o", OUT, "--force-overwrites", URL,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    sizes = []
    for entry in os.listdir("/tmp"):
        if entry.startswith("pd_probe_"):
            path = "/tmp/" + entry
            sizes.append(f"{entry}:{os.path.getsize(path)}B")
            os.remove(path)
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:130]
    print(f"{name:24} rc={result.returncode} files={','.join(sizes) or '-'} err={err}")
