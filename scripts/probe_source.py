"""Probe remote video sources: direct MP4 fetch then yt-dlp on an mp4 URL."""
from __future__ import annotations

import os
import subprocess

import httpx

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
CANDIDATES = [
    "https://download.samplelib.com/mp4/sample-30s.mp4",
    "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/360/Big_Buck_Bunny_360_10s_1MB.mp4",
    "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerJoyrides.mp4",
]

for url in CANDIDATES:
    try:
        with httpx.stream("GET", url, timeout=60, follow_redirects=True) as response:
            head = next(response.iter_bytes(2048), b"")
        print(f"{url[:60]:60} http={response.status_code} first={len(head)}B ctype={response.headers.get('content-type')}")
    except httpx.HTTPError as exc:
        print(f"{url[:60]:60} exception {exc}")
        continue
    cmd = [
        YTDLP, "--no-warnings", "--force-ipv4", "--socket-timeout", "20",
        "-f", "best[ext=mp4]/best",
        "--download-sections", "*00:00:02-00:00:08",
        "-o", "/tmp/probe_%(id)s.%(ext)s", "--force-overwrites", url,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    files = [f for f in os.listdir("/tmp") if f.startswith("probe_")]
    info = ", ".join(f"{name}:{os.path.getsize('/tmp/' + name)}B" for name in files)
    for name in files:
        os.remove("/tmp/" + name)
    err = ((result.stderr or "").strip().splitlines() or [""])[-1][:120]
    print(f"    yt-dlp rc={result.returncode} files={info or '-'} err={err}")
