"""Probe the n8n host: is it alive at all, on which scheme/port?"""
from __future__ import annotations

import httpx

CANDIDATES = [
    "https://untidy-preshow-lucrative.ngrok-free.dev",
    "http://untidy-preshow-lucrative.ngrok-free.dev",
    "https://untidy-preshow-lucrative.ngrok-free.dev/rest/login",
]

for url in CANDIDATES:
    try:
        response = httpx.get(url, timeout=20, follow_redirects=True, headers={"ngrok-skip-browser-warning": "1"})
        print(f"{url:70} {response.status_code} {response.text[:90]!r}")
    except httpx.HTTPError as exc:
        print(f"{url:70} exception {exc}")
