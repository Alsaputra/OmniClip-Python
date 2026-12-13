"""Check that subtitle extraction works through the configured yt-dlp proxy."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.config import settings  # noqa: E402
from omniclip.subtitles import extract_subtitles_from_url  # noqa: E402

CANDIDATES = [
    "https://www.youtube.com/watch?v=iG9CE55wbtY",
    "https://www.youtube.com/watch?v=P8PIdNw8y-c",
    "https://www.youtube.com/watch?v=7bHqP8J3bUg",
]

print("proxy:", settings.ytdlp_proxy or "(none)")
for url in CANDIDATES:
    raw = extract_subtitles_from_url(url)
    print(f"{url} -> {'captions %d bytes' % len(raw) if raw else 'no captions'}")
    if raw:
        print("PASS: subtitle extraction works")
        raise SystemExit(0)

print("FAIL: no candidate produced captions")
raise SystemExit(1)
