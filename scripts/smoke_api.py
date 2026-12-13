"""Call every API route on the deployed service, including a real enqueue."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9120"
ENV_FILE = Path("/opt/omniclip/.env")


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.is_file():
        for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


env = load_env()
token = env.get("OMNICLIP_API_TOKEN", "")
secret = env.get("TELEGRAM_WEBHOOK_SECRET", "")
auth = {"Authorization": f"Bearer {token}"}
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


with httpx.Client(base_url=BASE, timeout=60) as client:
    health = client.get("/health")
    check("GET /health", health.status_code == 200, health.text[:60])

    jobs = client.get("/api/jobs", params={"limit": 5}, headers=auth)
    body = jobs.json()
    check("GET /api/jobs", jobs.status_code == 200 and isinstance(body.get("data"), list), f"{len(body.get('data') or [])} rows")

    trends = client.post("/api/hunt-trends", json={"keyword": "podcast", "count": 2}, headers=auth)
    check("POST /api/hunt-trends enqueues", trends.status_code in (200, 202), trends.text[:100])

    workflows = client.get("/api/n8n/workflows", headers=auth)
    check("GET /api/n8n/workflows", workflows.status_code == 200, f"configured={workflows.json().get('configured')}")

    bad_auth = client.post("/api/process-video", json={"url": "https://youtu.be/x"})
    check("token required", bad_auth.status_code == 401, str(bad_auth.status_code))

    queued = client.post(
        "/api/process-video",
        json={"url": "https://www.youtube.com/watch?v=iG9CE55wbtY", "content_type": "podcast"},
        headers=auth,
    )
    payload = queued.json() if queued.headers.get("content-type", "").startswith("application/json") else {}
    check("POST /api/process-video enqueues", queued.status_code in (200, 202), json.dumps(payload)[:120])

    time.sleep(2)
    worker_state = client.get("/health").json()
    check("worker reachable", worker_state.get("status") == "ok", json.dumps(worker_state))

    webhook_wrong = client.post("/api/telegram/webhook", json={"update_id": 1})
    check("webhook rejects bad secret", webhook_wrong.status_code == 403, str(webhook_wrong.status_code))

    update = {"update_id": 700000 + int(time.time()) % 1000,
              "message": {"chat": {"id": 42}, "text": "/help"}}
    hook = client.post("/api/telegram/webhook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": secret})
    check("webhook /help handled", hook.status_code == 200 and hook.json()["result"]["handled"] is True, str(hook.status_code))

failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
