"""Arq worker: queue definition, cron jobs and job entrypoints."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from arq import cron
from arq.connections import RedisSettings

from . import analyze, db, render, telegram, trends
from .config import CLIPS_DIR, settings

log = logging.getLogger("omniclip.worker")


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def job_analyze(ctx: dict, **kwargs: Any) -> list[int]:
    return analyze.analyze(**kwargs)


async def job_render(ctx: dict, job_id: int, chat_id: str | None = None) -> dict | None:
    return render.render_clip(job_id, chat_id)


async def job_hunt(
    ctx: dict,
    keyword: str,
    mode: str = "podcast",
    limit: int = 1,
    chat_id: str | None = None,
) -> list[dict]:
    from . import queue

    options = {"chat_id": chat_id} if chat_id else {"chat_id": None}
    if chat_id:
        telegram.set_chat_id(chat_id)

    return trends.hunt(keyword, mode, limit, options, dispatch=queue.dispatch_analyze_sync)


async def cron_hunt(ctx: dict) -> list[dict]:
    return await job_hunt(ctx, "podcast indonesia", "podcast", 1)


async def cron_prune(ctx: dict) -> dict:
    return prune_clips(settings.retention_days)


def prune_clips(retention_days: int) -> dict:
    import time

    cutoff = time.time() - retention_days * 86400
    deleted = 0
    freed = 0
    if not CLIPS_DIR.is_dir():
        return {"deleted": 0, "bytes": 0}
    for entry in CLIPS_DIR.iterdir():
        if not entry.is_file():
            continue
        if entry.stat().st_mtime >= cutoff:
            continue
        size = entry.stat().st_size
        entry.unlink(missing_ok=True)
        deleted += 1
        freed += size
    log.info("pruned %s files (%s bytes)", deleted, freed)
    return {"deleted": deleted, "bytes": freed}


async def startup(ctx: dict) -> None:
    db.init_db()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs full request URLs at INFO, which exposes the bot token in the journal.
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def shutdown(ctx: dict) -> None:
    return None


class WorkerSettings:
    functions = [job_analyze, job_render, job_hunt]
    cron_jobs = [
        cron(cron_hunt, hour={0}, minute={0}, run_at_startup=False),
        cron(cron_prune, hour={3}, minute={0}, run_at_startup=False),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = redis_settings()
    max_jobs = 1
    job_timeout = 3600
    keep_result = 3600
    queue_name = "omniclip"


if __name__ == "__main__":
    from arq.cli import run_worker

    asyncio.run(run_worker("omniclip.worker.WorkerSettings"))
