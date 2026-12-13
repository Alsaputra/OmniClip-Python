"""Queue helpers shared by the web app and the worker."""
from __future__ import annotations

import asyncio
from typing import Any

from arq import create_pool

from .config import settings
from .worker import redis_settings


async def enqueue(name: str, **kwargs: Any) -> str | None:
    pool = await create_pool(redis_settings())
    try:
        job = await pool.enqueue_job(name, **kwargs, _queue_name="omniclip")
        return job.job_id if job else None
    finally:
        await pool.aclose()


def enqueue_sync(name: str, **kwargs: Any) -> str | None:
    return asyncio.run(enqueue(name, **kwargs))


def dispatch_analyze_sync(url: str, chat_id: str | None, mode: str) -> None:
    enqueue_sync("job_analyze", video_url=url, chat_id=chat_id, content_type=mode)
