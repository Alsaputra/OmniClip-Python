"""Analysis job: transcript -> AI clip proposals -> video_jobs rows.

Ported from App\\Jobs\\AnalyzePodcastJob.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from . import cache, db, prompts, telegram, trends
from .config import CLIPS_DIR, TEMP_DIR, settings
from .providers import ProviderError, build_chain, call_with_fallback
from .subtitles import extract_subtitles_from_url, extract_words_from_transcript, transcribe_with_groq
from .utils import milliseconds_to_time_format, parse_time_to_milliseconds, run

log = logging.getLogger("omniclip.analyze")


def _extract_audio(video_path: Path) -> Path | None:
    audio_path = TEMP_DIR / f"analyze_{video_path.stem}.mp3"
    result = run(
        [
            settings.ffmpeg_bin, "-y", "-nostdin", "-i", str(video_path),
            "-vn", "-c:a", "libmp3lame", "-q:a", "3", str(audio_path),
        ],
        timeout=1800,
    )
    return audio_path if result.returncode == 0 and audio_path.is_file() else None


def fetch_transcript(video_url: str) -> tuple[str, Any]:
    """Return (plain text, raw subtitle payload)."""
    if Path(video_url).is_file():
        audio = _extract_audio(Path(video_url))
        if audio and settings.groq_api_key:
            result = transcribe_with_groq(audio, settings.groq_api_key)
            audio.unlink(missing_ok=True)
            words = result["words"]
            text = " ".join(word["text"] for word in words)
            return text, {"words": words, "language": result.get("language")}
        return "", None

    raw = extract_subtitles_from_url(video_url)
    if not raw:
        return "", None
    words = extract_words_from_transcript(raw)
    text = " ".join(word["text"] for word in words)
    return text, words


def analyze(
    video_url: str,
    chat_id: str | None = None,
    content_type: str = "podcast",
    campaign_id: int | None = None,
    campaign_brief: str | None = None,
    campaign_rules: dict[str, Any] | None = None,
    subtitle_language: str = "id",
) -> list[int]:
    campaign_rules = campaign_rules or {}
    log.info("analyze start for %s", video_url)

    transcript_text, raw_words = fetch_transcript(video_url)
    if not transcript_text.strip():
        match = re.search(r"(?:v=|/embed/|youtu\.be/|/v/|watch\?v=)([^#&?/]{11})", video_url)
        if match:
            cache.set(f"trend_attempted_{match.group(1)}", "1", ttl_seconds=6 * 3600)
        telegram.send_message(
            f"🚨 ERROR OMNICLIP 🚨\n\nProses: AnalyzePodcastJob\nVideo: {video_url}\n"
            "Detail: Subtitle/transkrip video tidak ditemukan atau tidak tersedia.",
            chat_id=chat_id,
        )
        return []

    chunks = prompts.chunk_transcript(transcript_text, 25000)
    system_prompt = prompts.build_system_prompt(content_type, campaign_rules, campaign_brief)
    chain = build_chain()
    if not chain:
        telegram.send_message(
            f"🚨 ERROR OMNICLIP 🚨\n\nTidak ada provider AI yang dikonfigurasi.\nVideo: {video_url}",
            chat_id=chat_id,
        )
        return []

    all_clips: list[dict[str, Any]] = []
    active_index = 0
    used_label = chain[0].label

    for index, chunk in enumerate(chunks):
        user_prompt = prompts.build_user_prompt(chunk, index, len(chunks), content_type)
        try:
            raw_text, used_label, active_index = call_with_fallback(chain, system_prompt, user_prompt, active_index)
        except ProviderError as exc:
            telegram.send_message(
                f"❌ Gagal menganalisis video dengan {used_label}: {exc}\nVideo: {video_url}", chat_id=chat_id
            )
            continue
        clips = prompts.parse_ai_response(raw_text)
        for clip in clips:
            if isinstance(clip, dict):
                clip["_chunk_index"] = index
                all_clips.append(clip)

    if not all_clips:
        telegram.send_message(
            f"🚨 ERROR OMNICLIP 🚨\n\nProses: AnalyzePodcastJob\nVideo: {video_url}\n"
            f"Detail: Tidak ditemukan segmen viral yang sesuai ({used_label}).",
            chat_id=chat_id,
        )
        return []

    def score(clip: dict[str, Any]) -> int:
        return int(clip.get("skor_hook") or clip.get("viral_score") or clip.get("viral_percentage") or 0)

    if (content_type or "podcast").lower() == "gaming" and len(chunks) > 1:
        first_chunk = [c for c in all_clips if c.get("_chunk_index") == 0]
        later = [c for c in all_clips if c.get("_chunk_index") != 0]
        first_chunk.sort(key=score, reverse=True)
        later.sort(key=score, reverse=True)
        segments = (first_chunk[:1] + later[:4]) if later else first_chunk[:5]
    else:
        all_clips.sort(key=score, reverse=True)
        segments = all_clips[:5]

    campaign_limit = None
    banned: list[str] = []
    if campaign_id is not None:
        campaign_limit = max(1, int(campaign_rules.get("clip_count", 3)))
        banned = [str(word).lower() for word in campaign_rules.get("banned_words", [])]
        segments = [segment for segment in segments if not prompts.segment_violates_banned_words(segment, banned)]

    max_sub_ms = None
    if isinstance(raw_words, list) and raw_words:
        max_sub_ms = int(raw_words[-1]["end_ms"])

    created: list[int] = []
    summary_lines: list[str] = []
    accepted_ranges: list[dict[str, float]] = []

    for segment in segments:
        if campaign_limit is not None and len(created) >= campaign_limit:
            break
        if not isinstance(segment, dict):
            continue

        title = segment.get("judul_ide") or segment.get("judul") or segment.get("title") or "Viral Segment"
        hook_text = segment.get("hook_text") or ""
        thumbnail = segment.get("teks_thumbnail") or ""
        start_phrase = (str(segment.get("start_phrase")).strip() if segment.get("start_phrase") else None)
        end_phrase = (str(segment.get("end_phrase")).strip() if segment.get("end_phrase") else None)
        caption_post = segment.get("caption_post") or segment.get("caption")
        hashtags = [str(tag).strip() for tag in (segment.get("hashtags") or []) if str(tag).strip()]
        hook_score = max(1, min(100, int(score(segment) or 85)))
        kategori = segment.get("kategori_emosi") or "Edukasi"
        emoji = segment.get("emoji_kategori")
        if not emoji:
            lowered = kategori.lower()
            if "lucu" in lowered or "komedi" in lowered:
                emoji = "🤣"
            elif "haru" in lowered or "inspiratif" in lowered:
                emoji = "🥺"
            elif "kejut" in lowered or "twist" in lowered:
                emoji = "🤯"
            elif "debat" in lowered or "konflik" in lowered:
                emoji = "⚔️"
            else:
                emoji = "🧠"

        analysis = segment.get("analisis_hook") if isinstance(segment.get("analisis_hook"), dict) else {}
        weakness = (
            analysis.get("kelemahan_utama")
            or segment.get("alasan_viral")
            or segment.get("alasan")
            or segment.get("reason")
            or "Perlu penguatan retensi awal"
        )
        hook_v2 = segment.get("hook_v2_segments") if isinstance(segment.get("hook_v2_segments"), list) else []
        keep_segments = prompts.sanitize_keep_segments(segment.get("keep_segments") or [])
        typography = segment.get("typography_highlights") or []

        first_keep_start = (
            str(keep_segments[0]["start"]) if keep_segments
            else str(segment.get("body_start_time") or segment.get("start_time") or segment.get("hook_start_time") or "00:00:00")
        )
        last_keep_end = (
            str(keep_segments[-1]["end"]) if keep_segments
            else str(segment.get("body_end_time") or segment.get("end_time") or "00:01:00")
        )
        first_hook_start = (
            str(hook_v2[0]["start"]) if hook_v2
            else str(segment.get("hook_start_time") or first_keep_start)
        )
        first_hook_end = str(hook_v2[0]["end"]) if hook_v2 else segment.get("hook_end_time")

        if max_sub_ms:
            first_keep_start = prompts.sanitize_timestamp_against_max(first_keep_start, max_sub_ms)
            last_keep_end = prompts.sanitize_timestamp_against_max(last_keep_end, max_sub_ms)
            first_hook_start = prompts.sanitize_timestamp_against_max(first_hook_start, max_sub_ms)
            if first_hook_end:
                first_hook_end = prompts.sanitize_timestamp_against_max(first_hook_end, max_sub_ms)

        if campaign_id is not None:
            first_keep_start, last_keep_end = prompts.apply_campaign_duration(
                first_keep_start,
                last_keep_end,
                max_sub_ms,
                raw_words if isinstance(raw_words, list) else [],
                int(campaign_rules.get("min_duration", 15)),
                int(campaign_rules.get("max_duration", 60)),
            )
            first_hook_start = first_keep_start
            keep_segments = prompts.constrain_keep_segments_to_window(
                keep_segments, first_keep_start, last_keep_end, max(1, int(campaign_rules.get("min_duration", 15)))
            )
            range_start = parse_time_to_milliseconds(first_keep_start) / 1000
            range_end = parse_time_to_milliseconds(last_keep_end) / 1000
            if prompts.ranges_overlap(accepted_ranges, range_start, range_end):
                continue
            accepted_ranges.append({"start": range_start, "end": range_end})

        job = db.create_video_job(
            campaign_id=campaign_id,
            video_url=video_url,
            title=title,
            content_type=content_type or "podcast",
            aspect_ratio=campaign_rules.get("aspect_ratio"),
            subtitle_language=subtitle_language,
            kategori_emosi=kategori,
            start_time=first_keep_start,
            end_time=last_keep_end,
            hook_start_time=first_hook_start,
            hook_end_time=first_hook_end,
            body_start_time=first_keep_start,
            body_end_time=last_keep_end,
            start_phrase=start_phrase,
            end_phrase=end_phrase,
            viral_percentage=hook_score,
            viral_score=hook_score,
            hook_v2_segments=hook_v2,
            keep_segments=keep_segments,
            typography_highlights=typography,
            transcript_json=raw_words,
            status="waiting_approval",
            viral_hooks_json={
                "kategori_emosi": kategori,
                "emoji_kategori": emoji,
                "judul_ide": title,
                "teks_thumbnail": thumbnail,
                "hook_text": hook_text,
                "start_phrase": start_phrase,
                "end_phrase": end_phrase,
                "caption_post": caption_post,
                "hashtags": hashtags,
                "skor_hook": hook_score,
                "viral_score": hook_score,
                "analisis_hook": analysis,
                "kelemahan_utama": weakness,
                "hook_v2_segments": hook_v2,
                "keep_segments": keep_segments,
                "typography_highlights": typography,
            },
        )
        created.append(int(job["id"]))
        summary_lines.append(
            f"{emoji} [{kategori}]\n"
            f"🎬 *Klip #{job['id']}: {title}*\n"
            f"🪝 *Skor Hook:* {hook_score}/100\n"
            + (f"💬 *Hook:* \"{hook_text}\"\n" if hook_text else "")
            + (f"🖼 *Thumbnail:* \"{thumbnail}\"\n" if thumbnail else "")
            + (f"📝 *Caption:* \"{caption_post}\"\n" if caption_post else "")
            + (f"🏷 *Tags:* {' '.join('#' + tag.lstrip('#') for tag in hashtags)}\n" if hashtags else "")
            + f"⏱ *Rentang:* {first_keep_start} - {last_keep_end}\n"
            f"💡 *Kelemahan:* {weakness}\n"
        )

    if not created:
        telegram.send_message(
            f"🚨 ERROR OMNICLIP 🚨\n\nProses: AnalyzePodcastJob\nVideo: {video_url}\n"
            "Detail: Tidak ada klip yang lolos seleksi.",
            chat_id=chat_id,
        )
        return []

    keyboard = [
        [
            {"text": f"🇮🇩 ID #{job_id}", "callback_data": f"render_{job_id}_id"},
            {"text": f"🇬🇧 EN #{job_id}", "callback_data": f"render_{job_id}_en"},
            {"text": f"🌐 Auto #{job_id}", "callback_data": f"render_{job_id}_auto"},
        ]
        for job_id in created
    ]
    header = {
        "gaming": "🎯 *HASIL ANALISIS GAMEPLAY GAMING*\n\n",
        "vlog": "🎯 *HASIL ANALISIS VIRAL VLOG*\n\n",
    }.get(content_type, "🎯 *HASIL ANALISIS VIRAL PODCAST*\n\n")
    message = (
        header
        + f"OmniClip berhasil menemukan {len(created)} momen viral potensial:\n\n"
        + "\n".join(summary_lines)
        + f"Pilih klip dan bahasa subtitle yang ingin dirender:\n\n🤖 Analisis oleh: {used_label}"
    )
    telegram.send_message(message, chat_id=chat_id, reply_markup={"inline_keyboard": keyboard})
    return created


def dispatch_analyze(url: str, chat_id: str | None, mode: str) -> None:
    from .queue import enqueue

    enqueue("analyze", video_url=url, chat_id=chat_id, content_type=mode)
