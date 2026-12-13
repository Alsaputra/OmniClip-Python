"""List yt-dlp formats through WARP vs direct, including manifest-less variants."""
from __future__ import annotations

import re
import subprocess

YTDLP = "/opt/omniclip/.venv/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=iG9CE55wbtY"

CASES = {
    "socks5h": ["--proxy", "socks5h://127.0.0.1:40000"],
    "direct": [],
}

for name, extra in CASES.items():
    cmd = [YTDLP, "--no-warnings", "--force-ipv4", "--socket-timeout", "20", "-F", *extra, URL]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    lines = (result.stdout or "").splitlines()
    print(f"--- {name} rc={result.returncode} lines={len(lines)}")
    for line in lines[:40]:
        if re.match(r"^\d+", line.strip()) or "ID" in line:
            print("   ", line.strip()[:110])
    if result.returncode != 0:
        print("    err:", (result.stderr or "").strip().splitlines()[-1][:160])
