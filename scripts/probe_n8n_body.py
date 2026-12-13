import json

import httpx

response = httpx.get("https://untidy-preshow-lucrative.ngrok-free.dev", timeout=20, follow_redirects=True)
text = response.text
print("status", response.status_code, "len", len(text), "ctype", response.headers.get("content-type"))
for needle in ("ngrok", "tunnel", "not found", "404", "n8n", "ERR_NGROK"):
    print(f"  {needle!r}: {text.lower().count(needle.lower())}")
print(text[:400].replace("\n", " "))
