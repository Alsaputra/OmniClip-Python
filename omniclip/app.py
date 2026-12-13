"""FastAPI entrypoint: Telegram webhook plus the n8n worker API."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import briefs, clips, db, n8n, telegram, trends, videosource, webhook
from .config import CLIPS_DIR, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# httpx logs full request URLs at INFO, which exposes the bot token in the journal.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("omniclip.app")

app = FastAPI(title="OmniClip", version="2.0.0")


JOB_NAMES = {"analyze": "job_analyze", "render": "job_render", "hunt": "job_hunt"}


async def enqueue_job(name: str, **kwargs: Any) -> str | None:
    from . import queue

    return await queue.enqueue(JOB_NAMES.get(name, name), **kwargs)


class WebhookQueue:
    """Collects webhook enqueues synchronously, flushed once the handler returns."""

    def __init__(self) -> None:
        self.pending: list[tuple[str, dict[str, Any]]] = []

    def enqueue(self, name: str, **kwargs: Any) -> bool:
        self.pending.append((name, kwargs))
        return True

    async def flush(self) -> list[str | None]:
        results = [await enqueue_job(name, **kwargs) for name, kwargs in self.pending]
        self.pending.clear()
        return results


def require_token(authorization: str | None, omniclip_token: str | None) -> None:
    expected = settings.api_token
    if not expected:
        raise HTTPException(status_code=503, detail="OMNICLIP_API_TOKEN belum dikonfigurasi pada server.")
    provided = omniclip_token or ""
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or provided != expected:
        raise HTTPException(status_code=401, detail="Unauthorized.")


@app.on_event("startup")
async def on_startup() -> None:
    db.init_db()


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "service": "omniclip", "jobs": len(db.list_video_jobs(limit=1))}


# ------------------------------------------------------------------ telegram


@app.post("/api/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> JSONResponse:
    if not webhook.verify_secret(x_telegram_bot_api_secret_token):
        return JSONResponse({"ok": False, "error": "invalid secret"}, status_code=403)
    update = await request.json()
    queue = WebhookQueue()
    try:
        result = await run_in_threadpool(webhook.handle_update, update, queue)
    except Exception as exc:  # noqa: BLE001 - never fail the webhook
        log.exception("webhook handling failed")
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=200)
    await queue.flush()
    return JSONResponse({"ok": True, "result": result})


# --------------------------------------------------------------- worker api


@app.post("/api/process-video")
async def process_video(
    payload: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    raw_url = str(payload.get("url", "")).strip()
    if not raw_url:
        raise HTTPException(status_code=422, detail="url wajib diisi")
    if not raw_url.lower().startswith(("http://", "https://", "/hunt", "hunt ", "/trend", "trend ", "/cari", "cari ")):
        raise HTTPException(
            status_code=422,
            detail="url harus berupa tautan http(s) video, bukan teks biasa",
        )
    chat_id = str(payload["chat_id"]) if payload.get("chat_id") else None
    content_type = str(payload.get("content_type") or "podcast").lower()
    if content_type not in {"gaming", "vlog", "podcast"}:
        content_type = "podcast"
    subtitle_language = str(payload.get("subtitle_language") or "id")

    if raw_url.lower().startswith(("/hunt", "hunt ", "/trend", "trend ", "/cari", "cari ")):
        keyword = raw_url.split(" ", 1)[1].strip() if " " in raw_url else "trending youtube indonesia"
        results = trends.hunt(keyword, content_type, 1, {"chat_id": chat_id})
        return JSONResponse({"status": "success" if results else "empty", "data": results})

    try:
        normalized = videosource.normalize(raw_url)
    except videosource.VideoSourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if chat_id:
        telegram.set_chat_id(chat_id)
    job_id = await enqueue_job(
        "analyze",
        video_url=normalized,
        chat_id=chat_id,
        content_type=content_type,
        subtitle_language=subtitle_language,
    )
    return JSONResponse({
        "status": "success",
        "message": "Video berhasil dimasukkan ke antrean analisis",
        "url": normalized,
        "content_type": content_type,
        "subtitle_language": subtitle_language,
        "queued_job": job_id,
    })


@app.post("/api/render-clip")
async def render_clip_endpoint(
    payload: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    raw_id = str(payload.get("clip_id", "")).strip()
    if not raw_id:
        raise HTTPException(status_code=422, detail="clip_id wajib diisi")
    language = payload.get("subtitle_language")
    chat_id = str(payload["chat_id"]) if payload.get("chat_id") else None

    if raw_id.startswith("render_"):
        raw_id = raw_id[7:]
    if "_" in raw_id:
        identifier, _, suffix = raw_id.partition("_")
        if suffix in {"id", "en", "auto"}:
            raw_id = identifier
            language = language or suffix

    job = db.get_video_job(int(raw_id)) if raw_id.isdigit() else None
    if not job:
        raise HTTPException(status_code=404, detail=f"VideoJob dengan ID {raw_id} tidak ditemukan.")

    update_fields: dict[str, Any] = {"status": "processing"}
    if language in {"id", "en", "auto"}:
        update_fields["subtitle_language"] = language
    db.update_video_job(int(raw_id), **update_fields)

    queued = await enqueue_job("render", job_id=int(raw_id), chat_id=chat_id)
    return JSONResponse({
        "status": "success",
        "message": f"Proses render klip #{raw_id} berhasil dimulai.",
        "data": {
            "clip_id": int(raw_id),
            "title": job.get("title"),
            "status": "processing",
            "queued_job": queued,
        },
    })


@app.post("/api/campaign-clip")
async def campaign_clip(
    payload: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    video_url = str(payload.get("video_url") or "").strip()
    brief_url = str(payload.get("brief_url") or "").strip()
    brief_text = str(payload.get("brief") or "").strip()

    if brief_url:
        try:
            brief_text = briefs.fetch(brief_url)
        except briefs.BriefError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not brief_text:
        raise HTTPException(status_code=422, detail="Brief kampanye wajib diisi: kirim `brief` atau `brief_url`.")
    if not video_url:
        raise HTTPException(status_code=422, detail="Sumber video wajib diisi: kirim `video_url`.")

    try:
        source = videosource.normalize(video_url)
    except videosource.VideoSourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rules = clips.build_rules(payload)
    campaign = db.create_campaign(
        name=str(payload.get("name") or "Campaign"),
        source_video_url=source,
        brief_url=brief_url or None,
        brief_text=brief_text,
        rules=rules,
    )
    chat_id = str(payload["chat_id"]) if payload.get("chat_id") else None
    await enqueue_job(
        "analyze",
        video_url=source,
        chat_id=chat_id,
        content_type=str(payload.get("content_type") or "podcast"),
        subtitle_language=rules["subtitle_language"],
        campaign_id=int(campaign["id"]),
        campaign_brief=brief_text,
        campaign_rules=rules,
    )
    return JSONResponse({
        "status": "success",
        "message": f"Kampanye #{campaign['id']} berhasil dibuat dan sedang dianalisis sesuai brief.",
        "data": {
            "campaign_id": campaign["id"],
            "name": campaign["name"],
            "source_video": source,
            "brief_url": brief_url or None,
            "rules": rules,
            "status": campaign["status"],
        },
    }, status_code=202)


@app.post("/api/hunt-trends")
async def hunt_trends(
    payload: dict[str, Any],
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    mode = str(payload.get("mode") or "trending").lower()
    if mode not in {"podcast", "gaming", "vlog", "trending", "general", "umum"}:
        mode = "trending"
    defaults = {
        "gaming": "gaming viral indonesia",
        "podcast": "podcast indonesia",
        "vlog": "daily vlog indonesia",
    }
    keyword = str(payload.get("keyword") or defaults.get(mode, "trending youtube indonesia")).strip()
    limit = max(1, min(5, int(payload.get("limit") or 1)))
    results = trends.hunt(keyword, mode, limit, {
        "min_views": int(payload.get("min_views") or 25000),
        "published_days": int(payload.get("published_days") or 14),
        "chat_id": payload.get("chat_id"),
    })
    return JSONResponse({"status": "success", "count": len(results), "keyword": keyword, "mode": mode,
                         "data": results})


@app.get("/api/clips/{filename}")
async def serve_clip(filename: str):
    target = CLIPS_DIR / Path(filename).name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="not found")
    from fastapi.responses import FileResponse

    return FileResponse(target, media_type="video/mp4")


@app.get("/api/jobs")
async def list_jobs(
    limit: int = 10,
    status: str | None = None,
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    rows = db.list_video_jobs(limit=max(1, min(100, limit)), status=status)
    return JSONResponse({"status": "success", "count": len(rows), "data": rows})


@app.get("/api/n8n/workflows")
async def n8n_workflows(
    authorization: str | None = Header(default=None),
    x_omniclip_token: str | None = Header(default=None),
) -> JSONResponse:
    require_token(authorization, x_omniclip_token)
    return JSONResponse({"status": "success", "configured": n8n.is_configured(), "data": n8n.get_workflows()})
