import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from omniclip.config import settings as s

tests = {
    "tokenrouter_chat": (
        "POST",
        s.tokenrouter_base_url.rstrip("/") + "/chat/completions",
        {"model": s.tokenrouter_model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1},
    ),
    "n8n_v1_workflows": ("GET", s.n8n_base_url.rstrip("/") + "/api/v1/workflows", None),
    "n8n_rest_workflows": ("GET", s.n8n_base_url.rstrip("/") + "/rest/workflows", None),
    "n8n_root": ("GET", s.n8n_base_url.rstrip("/") + "/", None),
}
headers = {"Authorization": f"Bearer {s.tokenrouter_key}"}
for name, (method, url, body) in tests.items():
    hdrs = dict(headers) if name.startswith("token") else {"X-N8N-API-KEY": s.n8n_api_key}
    try:
        response = httpx.request(method, url, json=body, headers=hdrs, timeout=45)
        detail = response.text[:120].replace("\n", " ")
        print(f"{name:22} {response.status_code} {detail}")
    except Exception as exc:
        print(f"{name:22} exception {exc}")
