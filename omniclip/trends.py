"""YouTube trend discovery, ported from App\\Services\\TrendHunterService."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from . import cache, db, telegram
from .config import settings, ytdlp_proxy_args
from .utils import run

log = logging.getLogger("omniclip.trends")


def parse_iso8601_duration(value: str) -> int:
    if not value:
        return 0
    match = re.match(r"^P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?$", value)
    if not match:
        return 0
    return (
        int(match.group("d") or 0) * 86400
        + int(match.group("h") or 0) * 3600
        + int(match.group("m") or 0) * 60
        + int(match.group("s") or 0)
    )


def calculate_rank(views: int, published_ts: int | None = None, engagement: float = 0.02) -> float:
    if published_ts:
        age_days = max(1.0, (datetime.now(timezone.utc).timestamp() - published_ts) / 86400.0)
    else:
        age_days = 7.0
    return round((views / age_days) * (1.0 + 20.0 * engagement), 2)


def is_video_already_processed(video_id: str) -> bool:
    if not video_id:
        return False
    if cache.exists(f"trend_attempted_{video_id}"):
        return True
    with db.connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM video_jobs WHERE video_url LIKE ? LIMIT 1", (f"%{video_id}%",)
        ).fetchone()
    return row is not None


def search_youtube_api(keyword: str, api_key: str, published_days: int = 14) -> list[dict[str, Any]]:
    published_after = (datetime.now(timezone.utc) - timedelta(days=published_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    search = httpx.get(
        "https://www.googleapis.com/youtube/v3/search",
        params={
            "part": "snippet", "type": "video", "order": "viewCount", "maxResults": 25,
            "q": keyword, "regionCode": "ID", "relevanceLanguage": "id",
            "publishedAfter": published_after, "key": api_key,
        },
        timeout=20,
    )
    if search.status_code >= 300:
        raise RuntimeError(f"YouTube search failed: {search.text[:200]}")
    video_ids = [item["id"]["videoId"] for item in search.json().get("items", []) if "videoId" in item.get("id", {})]
    if not video_ids:
        return []

    details = httpx.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={"part": "snippet,contentDetails,statistics", "id": ",".join(video_ids), "key": api_key},
        timeout=20,
    )
    if details.status_code >= 300:
        raise RuntimeError(f"YouTube videos failed: {details.text[:200]}")

    results = []
    for video in details.json().get("items", []):
        video_id = video.get("id") or ""
        snippet = video.get("snippet") or {}
        stats = video.get("statistics") or {}
        content = video.get("contentDetails") or {}
        results.append({
            "id": video_id,
            "title": snippet.get("title", ""),
            "channel": snippet.get("channelTitle", ""),
            "views": int(stats.get("viewCount", 0) or 0),
            "likes": int(stats["likeCount"]) if "likeCount" in stats else None,
            "comments": int(stats["commentCount"]) if "commentCount" in stats else None,
            "published_at": snippet.get("publishedAt"),
            "duration_seconds": parse_iso8601_duration(content.get("duration", "")),
            "has_caption": str(content.get("caption", "")) == "true",
            "url": f"https://www.youtube.com/watch?v={video_id}",
        })
    return results


def search_ytdlp(keyword: str, count: int = 25) -> list[dict[str, Any]]:
    cmd = [settings.ytdlp_bin, *ytdlp_proxy_args(), "--flat-playlist", "-j", "--no-warnings", f"ytsearch{count}:{keyword}"]
    try:
        result = run(cmd, timeout=90)
    except Exception as exc:  # noqa: BLE001
        log.error("yt-dlp search failed: %s", exc)
        return []
    if result.returncode != 0:
        log.warning("yt-dlp search exit %s: %s", result.returncode, (result.stderr or "")[-300:])
        return []

    results = []
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not data.get("id"):
            continue
        published = None
        if data.get("timestamp"):
            published = datetime.fromtimestamp(int(data["timestamp"]), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        results.append({
            "id": data["id"],
            "title": data.get("title", ""),
            "channel": data.get("channel") or data.get("uploader", ""),
            "views": int(data.get("view_count") or 0),
            "likes": None,
            "comments": None,
            "published_at": published,
            "duration_seconds": int(data.get("duration") or 0),
            "url": data.get("webpage_url") or f"https://www.youtube.com/watch?v={data['id']}",
        })
    return results


def has_subtitles_available(video_url: str) -> bool:
    cmd = [
        settings.ytdlp_bin, *ytdlp_proxy_args(), "--skip-download", "--print",
        "%(subtitles.id)s | %(automatic_captions.id)s",
        "--retries", "1", "--socket-timeout", "10", "--no-playlist", video_url,
    ]
    try:
        result = run(cmd, timeout=30)
    except Exception:  # noqa: BLE001
        return False
    output = (result.stdout or "").strip()
    return bool(result.returncode == 0 and output and not output.startswith("NA | NA"))


def notify_found_video(video: dict[str, Any], mode: str, chat_id: str | None = None) -> None:
    duration = int(video.get("duration_seconds") or 0)
    header = {
        "podcast": "🎙️ <b>[TREND PODCAST] Podcast Trending Ditemukan!</b>",
        "gaming": "🎮 <b>[TREND GAMING] Video Gaming Trending Ditemukan!</b>",
        "vlog": "📹 <b>[TREND VLOG] Vlog Trending Ditemukan!</b>",
    }.get(mode, "🎬 <b>[TREND VIDEO] Video Trending YouTube Ditemukan!</b>")
    text = (
        f"{header}\n\n"
        f"🎬 <b>Judul:</b> {telegram.escape(video.get('title', ''))}\n"
        f"📺 <b>Channel:</b> {telegram.escape(video.get('channel', '-'))}\n"
        f"👀 <b>Views:</b> {int(video.get('views') or 0):,} · ⏱ <b>Durasi:</b> {duration // 60:02d}:{duration % 60:02d}\n"
        f"🔥 <b>Viral Velocity:</b> {video.get('rank_score', 0)}\n"
        f"🔗 {video.get('url', '')}"
    )
    telegram.send_message(text, chat_id=chat_id, parse_mode="HTML")


def hunt(keyword: str, mode: str = "podcast", limit: int = 1, options: dict[str, Any] | None = None,
         dispatch=None) -> list[dict[str, Any]]:
    options = options or {}
    min_views = int(options.get("min_views", 25000))
    published_days = int(options.get("published_days", 14))
    chat_id = options.get("chat_id") or telegram.get_chat_id()

    candidates: list[dict[str, Any]] = []
    if settings.youtube_api_key:
        try:
            candidates = search_youtube_api(keyword, settings.youtube_api_key, published_days)
        except Exception as exc:  # noqa: BLE001
            log.warning("YouTube API search failed: %s, falling back to yt-dlp", exc)
    if not candidates:
        candidates = search_ytdlp(keyword, 25)
    if not candidates:
        return []

    ranked = []
    for candidate in candidates:
        video_id = candidate.get("id") or ""
        views = int(candidate.get("views") or 0)
        duration = int(candidate.get("duration_seconds") or 0)
        if views and views < min_views:
            continue
        if views == 0:
            views = 50000
            candidate["views"] = views
        if duration and not (180 <= duration <= 7200):
            continue
        if is_video_already_processed(video_id):
            continue
        likes = candidate.get("likes")
        comments = candidate.get("comments")
        engagement = ((likes or 0) + (comments or 0)) / views if likes is not None and views else 0.02
        published_ts = None
        if candidate.get("published_at"):
            try:
                published_ts = int(datetime.fromisoformat(candidate["published_at"].replace("Z", "+00:00")).timestamp())
            except ValueError:
                published_ts = None
        score = calculate_rank(views, published_ts, engagement)
        if candidate.get("has_caption"):
            score = round(score * 1.15, 2)
        candidate["rank_score"] = score
        candidate["engagement"] = engagement
        ranked.append(candidate)

    ranked.sort(key=lambda item: item.get("rank_score", 0), reverse=True)

    picked: list[dict[str, Any]] = []
    for candidate in ranked:
        if len(picked) >= max(1, limit):
            break
        if not has_subtitles_available(candidate.get("url", "")):
            continue
        picked.append(candidate)
    if not picked and ranked:
        picked.append(ranked[0])

    for video in picked:
        if chat_id:
            telegram.set_chat_id(chat_id)
        notify_found_video(video, mode, chat_id)
        if dispatch is not None:
            dispatch(video.get("url", ""), chat_id, mode)
    return picked
