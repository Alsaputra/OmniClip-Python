"""Subtitle generation: boundary snapping, word grouping and ASS output.

Ported from App\\Services\\SubtitleGeneratorService (the ASS pipeline).
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx

from .cache import client as redis_client
from .config import SUBTITLE_DIR, TEMP_DIR, settings, ytdlp_proxy_args
from .utils import (
    clean_subtitle_text,
    extract_clean_words,
    milliseconds_to_ass_time,
    milliseconds_to_time_format,
    parse_time_to_milliseconds,
    run,
)

log = logging.getLogger("omniclip.subtitles")

HANGING_WORDS = {
    "seperti", "adalah", "karena", "kalau", "kalo", "yang", "dan", "tapi", "untuk",
    "jadi", "itu", "atau", "terus", "nah", "bahwa", "dengan",
}


# ---------------------------------------------------------------- transcript


def parse_json3_words(data: dict[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for event in data.get("events") or []:
        if not isinstance(event, dict):
            continue
        start = event.get("tStartMs")
        if start is None:
            continue
        segs = event.get("segs") or []
        for seg in segs:
            text = (seg.get("utf8") or "").strip()
            if not text or text == "\n":
                continue
            offset = int(seg.get("tOffsetMs") or 0)
            start_ms = int(start) + offset
            end_ms = start_ms + 200
            words.append({"text": text, "start_ms": start_ms, "end_ms": end_ms})
    return words


def parse_vtt_or_srt_words(content: str) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    pattern = re.compile(
        r"(\d{1,2}:)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(\d{1,2}:)?(\d{2}):(\d{2})[.,](\d{3})(.*)"
    )
    blocks = re.split(r"\n\s*\n", content.replace("\r\n", "\n"))
    for block in blocks:
        match = pattern.search(block)
        if not match:
            continue
        start_ms = parse_time_to_milliseconds(f"{match.group(1) or ''}{match.group(2)}:{match.group(3)}.{match.group(4)}")
        end_ms = parse_time_to_milliseconds(f"{match.group(5) or ''}{match.group(6)}:{match.group(7)}.{match.group(8)}")
        text_lines = block.splitlines()[1:]
        text = clean_subtitle_text(" ".join(line for line in text_lines if "-->" not in line))
        if not text:
            continue
        parts = text.split()
        span = max(1, end_ms - start_ms)
        for index, part in enumerate(parts):
            w_start = start_ms + int(span * index / len(parts))
            w_end = start_ms + int(span * (index + 1) / len(parts))
            words.append({"text": part, "start_ms": w_start, "end_ms": w_end})
    return words


def extract_words_from_transcript(transcript: Any) -> list[dict[str, Any]]:
    """Accept json3 dicts, VTT/SRT strings, or an already-normalised word list."""
    if transcript is None:
        return []
    if isinstance(transcript, str):
        stripped = transcript.strip()
        if not stripped:
            return []
        if stripped.startswith("{"):
            try:
                import json

                return parse_json3_words(json.loads(stripped))
            except (json.JSONDecodeError, TypeError):
                return []
        return parse_vtt_or_srt_words(stripped)
    if isinstance(transcript, list):
        out = []
        for item in transcript:
            if isinstance(item, dict) and "text" in item and "start_ms" in item:
                out.append({"text": str(item["text"]), "start_ms": int(item["start_ms"]), "end_ms": int(item["end_ms"])})
            elif isinstance(item, dict) and "text" in item and "start" in item:
                out.append({
                    "text": str(item["text"]),
                    "start_ms": parse_time_to_milliseconds(item["start"]),
                    "end_ms": parse_time_to_milliseconds(item.get("end", item["start"])),
                })
        return out
    if isinstance(transcript, dict):
        if "words" in transcript:
            return extract_words_from_transcript(transcript["words"])
        if "events" in transcript:
            return parse_json3_words(transcript)
    return []


def filter_and_offset_words(words: list[dict[str, Any]], clip_start_ms: int, clip_end_ms: int) -> list[dict[str, Any]]:
    out = []
    for word in words:
        start = int(word.get("start_ms", 0))
        end = int(word.get("end_ms", start))
        if end <= clip_start_ms or start >= clip_end_ms:
            continue
        clamped_start = max(start, clip_start_ms)
        clamped_end = min(end, clip_end_ms)
        if clamped_end <= clamped_start:
            continue
        out.append({
            "text": str(word.get("text", "")),
            "start_ms": clamped_start - clip_start_ms,
            "end_ms": clamped_end - clip_start_ms,
        })
    return out


# ------------------------------------------------------------------ snapping


def snap_boundaries(
    start_time: str,
    end_time: str,
    start_phrase: str | None = None,
    end_phrase: str | None = None,
    transcript: Any = None,
) -> dict[str, Any]:
    est_start = parse_time_to_milliseconds(start_time)
    est_end = parse_time_to_milliseconds(end_time)
    if est_end <= est_start:
        est_end = est_start + 30000

    words = extract_words_from_transcript(transcript) if transcript else []
    snapped_start = est_start
    snapped_end = est_end
    last_word_end = None

    if words:
        last_word_end = int(words[-1]["end_ms"])
        if est_start > last_word_end and est_start >= 3600000:
            reduced_start = est_start % 3600000
            reduced_end = est_end % 3600000
            if reduced_end <= reduced_start:
                reduced_end = reduced_start + (est_end - est_start)
            if reduced_start <= last_word_end:
                log.warning("snap: hour overflow %sms > %sms, adjusting", est_start, last_word_end)
                est_start = reduced_start
                est_end = min(reduced_end, last_word_end)
                snapped_start = est_start
                snapped_end = est_end

        clean_start = extract_clean_words(start_phrase) if start_phrase else []
        best_start_idx = None
        best_matches = 0
        if clean_start:
            window_min, window_max = max(0, est_start - 25000), est_start + 25000
            for index, word in enumerate(words):
                if word["start_ms"] < window_min or word["start_ms"] > window_max:
                    continue
                matches = 0
                for k, expected in enumerate(clean_start):
                    if index + k >= len(words):
                        break
                    candidate = re.sub(r"[^\w\s]", "", str(words[index + k]["text"]))
                    if candidate.lower() == expected:
                        matches += 1
                if matches > best_matches:
                    best_matches = matches
                    best_start_idx = index

        if best_start_idx is not None and best_matches >= min(2, len(clean_start)):
            snapped_start = int(words[best_start_idx]["start_ms"])
        else:
            snapped_start = int(min(words, key=lambda w: abs(int(w["start_ms"]) - est_start))["start_ms"])

        clean_end = extract_clean_words(end_phrase) if end_phrase else []
        best_end_idx = None
        best_end_matches = 0
        if clean_end:
            window_min, window_max = max(0, est_end - 25000), est_end + 25000
            for index, word in enumerate(words):
                if word["start_ms"] < window_min or word["start_ms"] > window_max:
                    continue
                matches = 0
                for k, expected in enumerate(clean_end):
                    if index + k >= len(words):
                        break
                    candidate = re.sub(r"[^\w\s]", "", str(words[index + k]["text"]))
                    if candidate.lower() == expected:
                        matches += 1
                if matches > best_end_matches:
                    best_end_matches = matches
                    best_end_idx = index + len(clean_end) - 1

        if best_end_idx is not None and best_end_matches >= min(2, len(clean_end)):
            snapped_end_idx = min(len(words) - 1, best_end_idx)
        else:
            snapped_end_idx = min(
                range(len(words)), key=lambda i: abs(int(words[i]["end_ms"]) - est_end)
            )

        max_end_ms = est_end + 4500
        max_clip_ms = 65000
        while snapped_end_idx < len(words) - 1:
            if words[snapped_end_idx]["end_ms"] - snapped_start >= max_clip_ms:
                break
            if words[snapped_end_idx]["end_ms"] >= max_end_ms:
                break
            current = re.sub(r"[^\w\s]", "", str(words[snapped_end_idx]["text"])).lower()
            next_word = words[snapped_end_idx + 1]
            pause = int(next_word["start_ms"]) - int(words[snapped_end_idx]["end_ms"])
            is_hanging = current in HANGING_WORDS
            if is_hanging or pause < 400:
                if not is_hanging and pause >= 450:
                    break
                snapped_end_idx += 1
            else:
                break

        snapped_end = int(words[snapped_end_idx]["end_ms"])

    final_start = max(0, snapped_start - 300)
    final_end = snapped_end + 350

    if final_end <= final_start + 10000:
        target = max(15000, est_end - est_start)
        if last_word_end is not None and final_start >= last_word_end - 15000:
            final_start = max(0, final_end - target)
        else:
            final_start = est_start
            final_end = est_start + target

    return {
        "start_time": milliseconds_to_time_format(final_start),
        "end_time": milliseconds_to_time_format(final_end),
        "start_seconds": round(final_start / 1000, 3),
        "end_seconds": round(final_end / 1000, 3),
        "duration_seconds": round((final_end - final_start) / 1000, 3),
    }


# --------------------------------------------------------------- transcription


def is_word_coverage_too_low(words: list[dict[str, Any]]) -> bool:
    if not words:
        return True
    if len(words) < 4:
        return True
    total_ms = max(1, int(words[-1]["end_ms"]) - int(words[0]["start_ms"]))
    covered = sum(max(0, int(w["end_ms"]) - int(w["start_ms"])) for w in words)
    return covered / total_ms < 0.15


def transcribe_with_groq(audio_path: str | Path, api_key: str, language: str | None = None,
                         prompt_hint: str | None = None) -> dict[str, Any]:
    path = Path(audio_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {"words": [], "language": None}
    data = {
        "model": settings.groq_model,
        "response_format": "verbose_json",
        "timestamp_granularities[]": "word",
    }
    language = (language or "").strip().lower()
    if language in {"id", "en"}:
        data["language"] = language
    if prompt_hint:
        data["prompt"] = prompt_hint.strip()[:250]
    try:
        with path.open("rb") as handle:
            response = httpx.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                data=data,
                files={"file": (path.name, handle, "audio/mpeg")},
                timeout=300,
            )
    except httpx.HTTPError as exc:
        log.error("groq transcription failed: %s", exc)
        return {"words": [], "language": None}

    if response.status_code >= 300:
        log.error("groq transcription failed (%s): %s", response.status_code, response.text[:300])
        return {"words": [], "language": None}

    payload = response.json()
    words = []
    for item in payload.get("words") or []:
        start = item.get("start")
        end = item.get("end")
        text = (item.get("word") or "").strip()
        if start is None or end is None or not text:
            continue
        words.append({"text": text, "start_ms": int(round(float(start) * 1000)), "end_ms": int(round(float(end) * 1000))})
    return {"words": words, "language": payload.get("language")}


# ------------------------------------------------------------- ai subtitle edit


def _aria_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.ariaseta_key}", "Content-Type": "application/json"}


def request_ariaseta_json(system_prompt: str, user_prompt: str, timeout: int = 30) -> Any:
    if not settings.ariaseta_key:
        return None
    body = {
        "model": settings.ariaseta_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
    }
    try:
        response = httpx.post(settings.ariaseta_base_url, headers=_aria_headers(), json=body, timeout=timeout)
        if response.status_code >= 300:
            log.warning("ariaseta request failed (%s)", response.status_code)
            return None
        content = response.json()["choices"][0]["message"]["content"]
        import json

        match = re.search(r"\{.*\}|\[.*\]", content, re.DOTALL)
        return json.loads(match.group(0) if match else content)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("ariaseta json request failed: %s", exc)
        return None


def refine_words_with_ariaseta(words: list[dict[str, Any]], context: str | None = None) -> list[dict[str, Any]]:
    if not settings.ariaseta_key or len(words) < 2:
        return words
    chunks: list[list[dict[str, Any]]] = [words[i:i + 120] for i in range(0, len(words), 120)]
    refined: list[dict[str, Any]] = []
    for chunk in chunks:
        texts = [w["text"] for w in chunk]
        system = (
            "You are a subtitle editor. Fix ASR spelling mistakes in Indonesian or English. "
            "Keep the exact same number of items and order. Reply with JSON only: {\"words\": [\"...\"]}."
        )
        user = f"Context: {context or 'video clip'}\nWords: {texts}"
        result = request_ariaseta_json(system, user)
        candidates = None
        if isinstance(result, dict):
            candidates = result.get("words")
        elif isinstance(result, list):
            candidates = result
        if not isinstance(candidates, list) or len(candidates) != len(chunk):
            refined.extend(chunk)
            continue
        for original, replacement in zip(chunk, candidates):
            text = str(replacement).strip() or original["text"]
            refined.append({**original, "text": text})
    return refined


# ------------------------------------------------------------- ass generation


def group_words_into_dialogue_lines(words: list[dict[str, Any]], target_language: str | None = None,
                                    max_words: int = 3, max_chars: int = 24, gap_ms: int = 600) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for word in words:
        if current:
            gap = int(word["start_ms"]) - int(current[-1]["end_ms"])
            chars = sum(len(w["text"]) + 1 for w in current) + len(word["text"])
            if gap > gap_ms or len(current) >= max_words or chars > max_chars:
                lines.append({"words": current})
                current = []
        current.append(word)
    if current:
        lines.append({"words": current})
    return lines


def resolve_font_name() -> str:
    for name in ("Montserrat Bold", "Montserrat", "DejaVu Sans", "Arial"):
        if shutil.which("fc-match"):
            result = run(["fc-match", "-f", "%{family}", name], timeout=10)
            if result.returncode == 0 and name.split()[0].lower() in (result.stdout or "").lower():
                return name
    return "DejaVu Sans"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "(").replace("}", ")")


ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},96,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,120,120,420,1
Style: Title,{font},72,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,8,90,90,220,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass_content(lines: list[dict[str, Any]], font_name: str, title: str | None,
                      duration_sec: float | None) -> str:
    out = [ASS_HEADER.format(font=font_name)]
    if title and duration_sec and duration_sec > 0:
        out.append(
            f"Dialogue: 1,{milliseconds_to_ass_time(0)},{milliseconds_to_ass_time(int(duration_sec * 1000))},"
            f"Title,,0,0,0,,{_ass_escape(title)}"
        )
    for line in lines:
        words = line["words"]
        if not words:
            continue
        start = int(words[0]["start_ms"])
        end = int(words[-1]["end_ms"]) + 60
        text_parts = []
        for index, word in enumerate(words):
            highlight = r"{\c&H0000D7FF&}" if index == len(words) - 1 else r"{\c&H00FFFFFF&}"
            text_parts.append(f"{highlight}{_ass_escape(str(word['text']).upper())}")
        text = " ".join(text_parts)
        out.append(
            f"Dialogue: 0,{milliseconds_to_ass_time(start)},{milliseconds_to_ass_time(end)},Default,,0,0,0,,{text}"
        )
    return "\n".join(out) + "\n"


def generate_ass_from_cut_audio(
    audio_path: str | Path,
    job_id: int,
    fallback_transcript: Any = None,
    clip_start_ms: int = 0,
    clip_end_ms: int = 0,
    title: str | None = None,
    duration_sec: float | None = None,
    content_type: str = "podcast",
    subtitle_language: str = "id",
) -> str | None:
    words: list[dict[str, Any]] = []
    source_language: str | None = None

    if settings.groq_api_key and Path(audio_path).is_file():
        result = transcribe_with_groq(audio_path, settings.groq_api_key, subtitle_language)
        words = result["words"]
        source_language = result["language"]
        if words and is_word_coverage_too_low(words):
            log.warning("whisper coverage too low for job %s, discarding", job_id)
            words = []
            source_language = None

    if not words and fallback_transcript:
        all_words = extract_words_from_transcript(fallback_transcript)
        words = filter_and_offset_words(all_words, clip_start_ms, clip_end_ms)

    if rec := _timing_source_override():
        if rec == "transcript" and fallback_transcript:
            all_words = extract_words_from_transcript(fallback_transcript)
            candidate = filter_and_offset_words(all_words, clip_start_ms, clip_end_ms)
            if candidate:
                words = candidate

    if words and settings.subtitle_ariaseta_editor:
        words = refine_words_with_ariaseta(words, title)

    if not words:
        log.warning("no words available for ASS job %s", job_id)
        return None

    cleaned: list[dict[str, Any]] = []
    for word in words:
        text = re.sub(r"[^\w\s]", "", str(word["text"])).lower().strip()
        if text:
            cleaned.append({"text": text, "start_ms": int(word["start_ms"]), "end_ms": int(word["end_ms"])})
    if not cleaned:
        return None

    if content_type.lower() == "gaming":
        cleaned = filter_gaming_words(cleaned, title)
        if not cleaned:
            return None

    lines = group_words_into_dialogue_lines(cleaned, subtitle_language)
    if not lines:
        return None

    if not duration_sec and clip_end_ms > clip_start_ms:
        duration_sec = (clip_end_ms - clip_start_ms) / 1000

    font_name = resolve_font_name()
    content = build_ass_content(lines, font_name, title, duration_sec)

    SUBTITLE_DIR.mkdir(parents=True, exist_ok=True)
    file_path = TEMP_DIR / f"clip_{job_id}.ass"
    file_path.write_text(content, encoding="utf-8")
    log.info("wrote ASS for job %s with %s dialogue lines", job_id, len(lines))
    return str(file_path)


def _timing_source_override() -> str | None:
    source = (settings.subtitle_timing_source or "").strip().lower()
    if source in {"transcript", "caption"}:
        return "transcript"
    return "whisper"


def filter_gaming_words(words: list[dict[str, Any]], _title: str | None = None) -> list[dict[str, Any]]:
    """Heuristic stand-in for the AI streamer filter: drop very short interjections."""
    kept = [w for w in words if len(w["text"]) > 1 or w["text"] in {"i", "a"}]
    return kept or words


# --------------------------------------------------------------- extraction


def extract_subtitles_from_url(video_url: str) -> str | None:
    SUBTITLE_DIR.mkdir(parents=True, exist_ok=True)
    prefix = f"subs_{abs(hash(video_url))}"
    template = str(SUBTITLE_DIR / f"{prefix}.%(ext)s")
    cmd = [
        settings.ytdlp_bin,
        *ytdlp_proxy_args(),
        "--retries", "1",
        "--socket-timeout", "10",
        "--write-auto-subs",
        "--write-subs",
        "--skip-download",
        "--sub-format", "json3",
        "--sub-langs", "id.*,en.*,all",
        "-o", template,
        "--no-playlist",
        video_url,
    ]
    try:
        run(cmd, timeout=180)
    except subprocess.SubprocessError as exc:
        log.error("subtitle extraction failed: %s", exc)

    for suffix in (".json3", ".vtt", ".srt"):
        for file in SUBTITLE_DIR.glob(f"{prefix}*{suffix}"):
            content = file.read_text(encoding="utf-8", errors="replace")
            for leftover in SUBTITLE_DIR.glob(f"{prefix}*"):
                leftover.unlink(missing_ok=True)
            return content
    return None
