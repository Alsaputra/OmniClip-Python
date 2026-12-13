"""Small Redis-backed cache for chat state, history and trend dedupe."""
from __future__ import annotations

import json
from typing import Any

import redis

from .config import settings

_client: redis.Redis | None = None


def client() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(settings.redis_url, decode_responses=True)
    return _client


def get(key: str) -> str | None:
    try:
        return client().get(key)
    except redis.RedisError:
        return None


def set(key: str, value: str | int | float, ttl_seconds: int | None = None) -> None:
    try:
        if ttl_seconds:
            client().set(key, str(value), ex=ttl_seconds)
        else:
            client().set(key, str(value))
    except redis.RedisError:
        pass


def put_json(key: str, value: Any, ttl_seconds: int | None = None) -> None:
    set(key, json.dumps(value, ensure_ascii=False), ttl_seconds)


def get_json(key: str) -> Any:
    raw = get(key)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def forget(key: str) -> None:
    try:
        client().delete(key)
    except redis.RedisError:
        pass


def exists(key: str) -> bool:
    try:
        return bool(client().exists(key))
    except redis.RedisError:
        return False
