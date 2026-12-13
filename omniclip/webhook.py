"""Telegram webhook handling, ported from App\\Http\\Controllers\\TelegramWebhookController.

Commands:
  /campaign <video_url> | <brief_url or text> [| key=value; key=value]
  /campaign   -> guided flow (asks for video, then brief)
  /status     -> last campaigns
  /cancel     -> reset the guided flow
"""
from __future__ import annotations

import hmac
import logging
import random
import re
import string
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from . import assistant, briefs, cache, clips, db, n8n_forward, telegram, videosource
from .config import CAMPAIGN_SOURCES_DIR, settings

log = logging.getLogger("omniclip.webhook")

STATE_TTL_SECONDS = 30 * 60
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SUPPORTED_EXTENSIONS = {"mp4", "mov", "mkv", "webm", "m4v"}
SUPPORTED_MIME_PREFIX = "video/"
RENDER_CALLBACK_PATTERN = re.compile(r"^render_(\d+)(?:_(id|en|auto))?$", re.IGNORECASE)
COMMAND_PATTERN = re.compile(r"^/([a-zA-Z0-9_]+)(?:@\w+)?(?:\s+(.*))?$", re.DOTALL)
URL_PATTERN = re.compile(r"^https?://\S+$", re.IGNORECASE)
DURATION_RANGE_PATTERN = re.compile(r"^(\d+)\s*-\s*(\d+)$")

CONTENT_TYPES = {"podcast", "gaming", "vlog", "trending"}
INTEGER_KEYS = {"clip_count", "min_duration", "max_duration"}
OPTION_ALIASES = {
    "klip": "clip_count",
    "jumlah": "clip_count",
    "jumlah_klip": "clip_count",
    "clip": "clip_count",
    "min": "min_duration",
    "min_durasi": "min_duration",
    "max": "max_duration",
    "max_durasi": "max_duration",
    "rasio": "aspect_ratio",
    "aspek": "aspect_ratio",
    "bahasa": "subtitle_language",
    "subtitle": "subtitle_language",
    "larangan": "banned_words",
    "wajib": "required_elements",
    "nama": "name",
    "tipe": "content_type",
}
DEFAULT_RULES = {
    "clip_count": 3,
    "min_duration": 15,
    "max_duration": 60,
    "aspect_ratio": "9:16",
    "subtitle_language": "id",
    "banned_words": [],
    "required_elements": [],
}

class QueueProtocol(Protocol):
    def enqueue(self, name: str, **kwargs: Any) -> Any:
        ...


def verify_secret(header_value: str | None) -> bool:
    """Check the X-Telegram-Bot-Api-Secret-Token header against configured secret."""
    secret = settings.telegram.webhook_secret
    if not secret:
        return False

    return hmac.compare_digest(secret.encode("utf-8"), (header_value or "").encode("utf-8"))


def handle_update(update: dict, queue: QueueProtocol) -> dict[str, Any]:
    """Handle a single Telegram update and report whether it was consumed."""
    update_id = update.get("update_id")
    if update_id is not None:
        key = f"telegram_update_{update_id}"
        if cache.exists(key):
            return {"ok": True, "duplicate": True, "handled": True}
        cache.set(key, "1", ttl_seconds=3600)

    handled = False

    try:
        callback = update.get("callback_query")
        message = update.get("message")

        if isinstance(callback, dict):
            handled = handle_callback_query(callback, queue)
        elif isinstance(message, dict):
            handled = handle_message(message, queue)
    except Exception as exc:  # noqa: BLE001 - a bad update must not break the webhook
        log.error("webhook handler failed: %s", exc)

    # n8n reads this flag to decide whether it still needs to route the update
    # itself (YouTube links, trend hunting, general chat).
    unhandled = not handled

    if unhandled and n8n_forward.is_configured() and forwardable_to_n8n(update):
        if n8n_forward.forward_update(update):
            return {"ok": True, "handled": False}

        log.warning("n8n forward failed, handling the update locally")
        handled = fallback_after_forward_failure(update, queue) or handled
    elif unhandled:
        handled = fallback_after_forward_failure(update, queue) or handled

    return {"ok": True, "handled": handled}


def fallback_after_forward_failure(update: dict, queue: QueueProtocol) -> bool:
     """Keep trend hunting alive when n8n is unreachable."""
     message = update.get("message")
     if not isinstance(message, dict):
         return False

     chat_id = str((message.get("chat") or {}).get("id") or "")
     text = str(message.get("text") or "").strip()
     if chat_id == "" or text == "" or looks_like_url(text):
         return False

     if not looks_like_trend_request(text):
         return False

     command, arguments = parse_command(text)
     if command is not None:
         text = arguments if command in ("hunt", "trend", "cari") else text

     return handle_trend_command(chat_id, text, queue)


def handle_message(message: dict, queue: QueueProtocol) -> bool:
    chat_id = str((message.get("chat") or {}).get("id") or "")

    if chat_id == "":
        return False

    if not is_allowed_chat(chat_id):
        log.warning("rejected telegram chat %s (not in TELEGRAM_ALLOWED_CHAT_IDS)", chat_id)
        reply(chat_id, "⛔ Chat ini tidak diizinkan menggunakan OmniClip.")
        return True

    telegram.set_chat_id(chat_id)

    media = extract_video_media(message)
    if media is not None:
        handle_video_upload(chat_id, media)
        return True

    text = str(message.get("text") or "").strip()

    if text == "":
        return False

    command, arguments = parse_command(text)

    if command is None:
        return continue_flow(chat_id, text, queue)

    if command in ("start", "help", "bantuan"):
        return reply_and_handle(chat_id, help_text())
    if command in ("campaign", "kampanye"):
        return handle_campaign_command(chat_id, arguments, queue)
    if command == "status":
        return reply_and_handle(chat_id, status_text())
    if command == "render":
        return handle_render_command(chat_id, arguments, queue)
    if command in ("cancel", "batal"):
        return reply_and_handle(chat_id, "Dibatalkan. Ketik /campaign untuk memulai lagi.", cancel_flow=True)
    if command in ("hunt", "trend", "cari"):
        return handle_trend_command(chat_id, arguments, queue)

    return reply_and_handle(chat_id, f"Perintah /{command} tidak dikenal.\n\n{help_text()}")


def reply_and_handle(chat_id: str, text: str, cancel_flow: bool = False) -> bool:
    if cancel_flow:
        cache.forget(state_key(chat_id))

    reply(chat_id, text)

    return True


def extract_video_media(message: dict) -> dict[str, Any] | None:
    video = message.get("video")

    if isinstance(video, dict) and video.get("file_id"):
        return {
            "file_id": str(video["file_id"]),
            "file_name": str(video.get("file_name") or "video.mp4"),
            "file_size": int(video.get("file_size") or 0),
            "mime_type": str(video.get("mime_type") or "video/mp4"),
        }

    document = message.get("document")

    if not isinstance(document, dict) or not document.get("file_id"):
        return None

    mime_type = str(document.get("mime_type") or "").lower()
    file_name = str(document.get("file_name") or "")
    extension = Path(file_name).suffix.lower().lstrip(".")

    if not mime_type.startswith(SUPPORTED_MIME_PREFIX) and extension not in SUPPORTED_EXTENSIONS:
        reply(
            str((message.get("chat") or {}).get("id") or ""),
            "❌ File itu bukan video. Kirim file MP4/MOV/MKV/WebM, atau link YouTube/Google Drive.",
        )
        return None

    return {
        "file_id": str(document["file_id"]),
        "file_name": file_name or "video.mp4",
        "file_size": int(document.get("file_size") or 0),
        "mime_type": mime_type or "video/mp4",
    }


def handle_video_upload(chat_id: str, media: dict[str, Any]) -> None:
    if media["file_size"] > MAX_UPLOAD_BYTES:
        size_mb = _megabytes(media["file_size"])
        reply(
            chat_id,
            f"❌ File terlalu besar ({size_mb} MB). Bot Telegram hanya bisa mengunduh file sampai 20 MB.\n\n"
            "Untuk video lebih besar, unggah ke Google Drive lalu kirim link-nya "
            "(akses: Siapa saja yang memiliki link).",
        )
        return

    extension = Path(media["file_name"]).suffix.lower().lstrip(".")

    if extension not in SUPPORTED_EXTENSIONS:
        extension = "mov" if "quicktime" in media["mime_type"] else "mp4"

    storage_path = str(CAMPAIGN_SOURCES_DIR / f"{_timestamp()}_{_random_suffix(8)}.{extension}")
    local_path = telegram.download_file(media["file_id"], storage_path)

    if local_path is None:
        reply(
            chat_id,
            "❌ Gagal mengunduh video dari Telegram. Coba kirim ulang, atau pakai link Google Drive.",
        )
        return

    size_mb = _megabytes(Path(local_path).stat().st_size) if Path(local_path).is_file() else "0"

    put_state(chat_id, {"step": "brief", "video_url": local_path})
    reply(
        chat_id,
        f"✅ Video diterima ({size_mb} MB).\n\n"
        "Sekarang kirim brief kampanye: link Google Docs/Sheets/web, atau tulis teks brief langsung di chat.\n\n"
        "Ketik /cancel untuk membatalkan.",
    )


def handle_callback_query(callback: dict, queue: QueueProtocol) -> bool:
    callback_id = str(callback.get("id") or "")
    data = str(callback.get("data") or "")
    chat_id = str(((callback.get("message") or {}).get("chat") or {}).get("id") or "")

    if callback_id == "":
        return False

    if chat_id != "" and not is_allowed_chat(chat_id):
        telegram.answer_callback_query(callback_id, "Chat tidak diizinkan.")
        return True

    match = RENDER_CALLBACK_PATTERN.match(data)
    if match is None:
        telegram.answer_callback_query(callback_id, "Aksi tidak dikenal.")
        return True

    clip_id = int(match.group(1))
    language = (match.group(2) or "").lower() or None

    job = dispatch_render(clip_id, language, chat_id or None, queue)

    if job is None:
        telegram.answer_callback_query(callback_id, f"Klip #{clip_id} tidak ditemukan.")
        return True

    language_label = (str(job.get("subtitle_language") or "id") or "id").upper()

    telegram.answer_callback_query(callback_id, f"Render klip #{clip_id} ({language_label}) dimulai.")
    reply(
        chat_id,
        f"🎬 Render klip #{clip_id} dimulai.\n"
        f"Bahasa subtitle: {language_label}\n\n"
        "Hasil akan dikirim otomatis setelah selesai.",
    )

    return True


def handle_render_command(chat_id: str, arguments: str, queue: QueueProtocol) -> bool:
    raw = arguments.strip()

    if raw.lower().startswith("render_"):
        raw = raw[7:]

    parts = raw.replace("_", " ").split()

    if not parts or not parts[0].isdigit():
        reply(chat_id, "❌ Format: /render <id_klip> [id|en|auto]\nContoh: /render 12 en")
        return True

    clip_id = int(parts[0])
    language = parts[1].lower() if len(parts) > 1 else None
    if language not in ("id", "en", "auto"):
        language = None

    job = dispatch_render(clip_id, language, chat_id, queue)

    if job is None:
        reply(chat_id, f"Klip #{clip_id} tidak ditemukan.")
        return True

    language_label = (str(job.get("subtitle_language") or "id") or "id").upper()

    reply(
        chat_id,
        f"🎬 Render klip #{clip_id} dimulai.\n"
        f"Bahasa subtitle: {language_label}\n\n"
        "Hasil akan dikirim otomatis setelah selesai.",
    )

    return True


def dispatch_render(clip_id: int, language: str | None, chat_id: str | None,
                    queue: QueueProtocol) -> dict[str, Any] | None:
    """Mark a clip for rendering and enqueue the render job (ClipRenderer::dispatch)."""
    job = db.get_video_job(clip_id)

    if job is None:
        return None

    update: dict[str, Any] = {"status": "processing"}
    if language in ("id", "en", "auto"):
        update["subtitle_language"] = language

    db.update_video_job(clip_id, **update)
    job = db.get_video_job(clip_id) or job

    target_chat_id = chat_id or telegram.get_chat_id()
    queue.enqueue("render", job_id=clip_id, chat_id=str(target_chat_id) if target_chat_id else None)

    return job



def handle_trend_command(chat_id: str, arguments: str, queue: QueueProtocol) -> bool:
    """Queue a trend hunt on the worker so the webhook answers quickly."""
    keyword = re.sub(r"^/?(?:hunt|trend|cari)\b", "", arguments.strip(), flags=re.IGNORECASE).strip()
    mode = "podcast"

    lowered = keyword.lower()
    if "gaming" in lowered:
        mode = "gaming"
    elif "vlog" in lowered:
        mode = "vlog"
    elif "trending" in lowered or "umum" in lowered:
        mode = "trending"

    if keyword == "":
        keyword = {
            "gaming": "gaming viral indonesia",
            "vlog": "daily vlog indonesia",
            "trending": "trending youtube indonesia",
        }.get(mode, "podcast indonesia")

    reply(
        chat_id,
        f"🔎 Mencari video trending untuk: {keyword}\n"
        "Hasil dikirim ke chat ini setelah pencarian selesai.",
    )
    queue.enqueue("hunt", keyword=keyword, mode=mode, limit=1, chat_id=chat_id)

    return True


def handle_campaign_command(chat_id: str, arguments: str, queue: QueueProtocol) -> bool:
    if arguments == "":
        put_state(chat_id, {"step": "video"})
        reply(
            chat_id,
            "🎬 Campaign mode\n\n"
            "Kirim sumber video:\n"
            "• Link YouTube / Google Drive / URL publik\n"
            "• Atau upload file video (MP4/MOV/MKV/WebM, maks 20 MB)\n\n"
            "Ketik /cancel untuk membatalkan.",
        )
        return True

    parts = [part.strip() for part in arguments.split("|", 2)]
    video_url = parts[0] if parts else ""

    if not looks_like_url(video_url):
        reply(
            chat_id,
            "❌ Link video tidak valid. Kirim URL lengkap (YouTube/Google Drive), upload file video, "
            "atau ketik /campaign untuk mode bertahap.",
        )
        return True

    if len(parts) == 1:
        put_state(chat_id, {"step": "brief", "video_url": video_url})
        reply(
            chat_id,
            "✅ Video diterima.\n\nSekarang kirim brief kampanye: link Google Docs/Sheets/web, "
            "atau tulis teks brief langsung di chat.",
        )
        return True

    brief = parts[1]
    options = parse_options(parts[2] if len(parts) > 2 else "")

    if brief == "":
        put_state(chat_id, {"step": "brief", "video_url": video_url})
        reply(chat_id, "Brief masih kosong. Kirim link brief atau teks brief.")
        return True

    start_campaign(chat_id, video_url, brief, options, queue)

    return True


def continue_flow(chat_id: str, text: str, queue: QueueProtocol) -> bool:
    state = cache.get_json(state_key(chat_id))

    if not isinstance(state, dict):
        # Bare trend words are left for n8n's own routing when forwarding is on;
        # otherwise the worker queues the hunt.
        if looks_like_trend_request(text):
            if n8n_forward.is_configured():
                return False
            return handle_trend_command(chat_id, text, queue)

        # YouTube links go through n8n's video pipeline while forwarding is on;
        # without it the worker analyses the link directly.
        if looks_like_youtube_link(text):
            if n8n_forward.is_configured():
                return False
            queue.enqueue("analyze", video_url=text.strip(), chat_id=chat_id, content_type="podcast")
            reply(chat_id, "Sip, link diterima. Video masuk antrean analisis. Saya kabari kalau klip siap.")
            return True

        answer = assistant.reply(chat_id, text)

        reply(
            chat_id,
            answer
            or "Maaf, AI sedang tidak bisa dihubungi. Coba lagi sebentar, "
            "atau ketik /help untuk melihat perintah yang tersedia.",
        )

        return True

    step = str(state.get("step") or "video")

    if step == "video":
        if not looks_like_url(text):
            reply(
                chat_id,
                "❌ Itu bukan link yang valid. Kirim URL video lengkap (YouTube/Google Drive), "
                "atau upload file video (maks 20 MB).",
            )
            return True

        put_state(chat_id, {"step": "brief", "video_url": text})
        reply(
            chat_id,
            "✅ Video diterima.\n\nSekarang kirim brief kampanye: link Google Docs/Sheets/web, "
            "atau tulis teks brief langsung.",
        )
        return True

    if step == "brief":
        video_url = str(state.get("video_url") or "")

        if video_url == "":
            cache.forget(state_key(chat_id))
            reply(chat_id, "Dibatalkan. Ketik /campaign untuk memulai lagi.")
            return True

        # Keep the state on failure so the user can retry the same step.
        if start_campaign(chat_id, video_url, text, {}, queue):
            cache.forget(state_key(chat_id))

        return True

    cache.forget(state_key(chat_id))
    reply(chat_id, "Dibatalkan. Ketik /campaign untuk memulai lagi.")

    return True


def start_campaign(chat_id: str, video_url: str, brief: str, options: dict[str, Any],
                   queue: QueueProtocol) -> bool:
    brief_url: str | None = None
    brief_text = brief

    if looks_like_url(brief):
        brief_url = brief

        try:
            brief_text = briefs.fetch(brief)
        except briefs.BriefError as exc:
            reply(chat_id, f"❌ Gagal mengambil brief: {exc}")
            return False

    if brief_text.strip() == "":
        reply(chat_id, "❌ Brief tidak boleh kosong.")
        return False

    rules = build_rules(options)

    video_path: str | None = None
    source_video = video_url

    if Path(video_url).is_file():
        # Telegram uploads arrive as a local absolute path.
        video_path = video_url
        source_video = ""

    try:
        if video_path is None:
            source_video = videosource.normalize(source_video)

        campaign = db.create_campaign(
            name=_campaign_name(options),
            source_video_url=None if video_path is not None else source_video,
            video_path=video_path,
            brief_url=(brief_url.strip() or None) if brief_url is not None else None,
            brief_text=brief_text,
            rules=rules,
            status="active",
        )
    except Exception as exc:  # noqa: BLE001 - surface the failure to the chat
        reply(chat_id, f"❌ Gagal membuat kampanye: {exc}")
        return False

    content_type = str(options.get("content_type") or "podcast").strip().lower()
    if content_type not in CONTENT_TYPES:
        content_type = "podcast"

    analysis_source = video_path if video_path is not None else source_video

    queue.enqueue(
        "analyze",
        video_url=analysis_source,
        chat_id=chat_id,
        content_type=content_type,
        subtitle_language=rules["subtitle_language"],
        campaign_id=campaign["id"],
        campaign_brief=brief_text,
        campaign_rules=rules,
    )

    db.log_agent(
        "OmniClip",
        "campaign_created",
        f"telegram chat_id:{chat_id} campaign #{campaign['id']} queued for analysis ({analysis_source})",
    )

    banned = ", ".join(rules["banned_words"])
    required = ", ".join(rules["required_elements"])

    reply(
        chat_id,
        "\n".join([
            f"✅ Kampanye #{campaign['id']} dibuat",
            "",
            f"Nama: {campaign['name']}",
            f"Video: {video_url}",
            f"Jumlah klip: {rules['clip_count']}",
            f"Durasi: {rules['min_duration']}-{rules['max_duration']} detik",
            f"Rasio: {rules['aspect_ratio']}",
            f"Subtitle: {rules['subtitle_language'].upper()}",
            f"Larangan: {banned}" if rules["banned_words"] else "Larangan: -",
            f"Wajib ada: {required}" if rules["required_elements"] else "Wajib ada: -",
            "",
            "AI sedang menganalisis video. Hasil klip akan dikirim ke chat ini dengan tombol ID/EN/Auto.",
        ]),
    )

    return True


def status_text() -> str:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.name, c.status,
                   (SELECT COUNT(1) FROM video_jobs v WHERE v.campaign_id = c.id) AS clip_count
            FROM campaigns c
            ORDER BY c.id DESC
            LIMIT 5
            """
        ).fetchall()

    if not rows:
        return "Belum ada kampanye."

    lines = ["📋 Kampanye terakhir", ""]

    for row in rows:
        lines.append(f"#{row['id']} {row['name']}")
        lines.append(f"   Status: {row['status']} · {row['clip_count']} klip")

    return "\n".join(lines)


def parse_command(text: str) -> tuple[str | None, str]:
    """Parse "/command@bot arguments" into (command, arguments)."""
    match = COMMAND_PATTERN.match(text)

    if match is None:
        return None, text

    return match.group(1).lower(), (match.group(2) or "").strip()


def parse_options(raw: str) -> dict[str, Any]:
    """Parse "clip_count=2; min_duration=20; max_duration=30" style options."""
    raw = raw.strip()

    if raw == "":
        return {}

    options: dict[str, Any] = {}

    for pair in re.split(r"[;\n]+", raw):
        if "=" not in pair:
            continue

        key, _, value = pair.partition("=")
        key = key.strip()
        value = value.strip()

        if key == "" or value == "":
            continue

        key = key.lower().replace("-", "_")
        key = OPTION_ALIASES.get(key, key)

        if key == "durasi":
            match = DURATION_RANGE_PATTERN.match(value)
            if match is not None:
                options["min_duration"] = int(match.group(1))
                options["max_duration"] = int(match.group(2))
            else:
                options["max_duration"] = _to_int(value)
            continue

        if key in INTEGER_KEYS:
            options[key] = _to_int(value)
            continue

        options[key] = value

    return options


def build_rules(options: dict[str, Any]) -> dict[str, Any]:
    """Normalize loose options into campaign rules (App\\Services\\CampaignCreator)."""
    return clips.build_rules(options)


def split_rule_list(value: Any) -> list[str]:
    """Split a comma/newline separated rule list into a clean, de-duplicated list."""
    return clips.split_rule_list(value)



def looks_like_url(value: str) -> bool:
    return URL_PATTERN.match(value.strip()) is not None


def looks_like_youtube_link(value: str) -> bool:
    lowered = value.lower()

    return "youtube.com" in lowered or "youtu.be" in lowered


def looks_like_trend_request(value: str) -> bool:
    lowered = value.strip().lstrip("/").lower()

    return re.match(r"^(hunt|trend|cari)\b", lowered) is not None


def is_allowed_chat(chat_id: str) -> bool:
    allowed = settings.telegram.allowed_chat_ids.strip()

    if allowed == "":
        return True

    ids = [item.strip() for item in allowed.split(",")]

    return chat_id in ids


def forwardable_to_n8n(update: dict[str, Any]) -> bool:
    """True when n8n may handle this update and its chat is permitted."""
    allowed = (getattr(settings, "n8n_forward_chat_ids", "") or "").strip()
    if not allowed:
        return True

    message = update.get("message") or update.get("callback_query") or {}
    chat = message.get("chat") if isinstance(message, dict) else None
    if not isinstance(chat, dict):
        return False

    ids = [item.strip() for item in allowed.split(",")]

    return str(chat.get("id") or "") in ids


def put_state(chat_id: str, state: dict[str, Any]) -> None:
    cache.put_json(state_key(chat_id), state, STATE_TTL_SECONDS)


def state_key(chat_id: str) -> str:
    return f"telegram_campaign_state_{chat_id}"


def reply(chat_id: str, text: str) -> None:
    if chat_id == "":
        return

    telegram.send_message(text, chat_id)


def help_text() -> str:
    return "\n".join([
        "🎬 OmniClip Campaign Mode",
        "",
        "Cara cepat:",
        "/campaign <link video> | <link brief atau teks brief>",
        "",
        "Contoh:",
        "/campaign https://youtu.be/xxxx | https://docs.google.com/document/d/xxxx/edit",
        "",
        "Sumber video yang didukung:",
        "• Link YouTube atau URL publik",
        "• Link file Google Drive (akses: Siapa saja yang memiliki link)",
        "• Upload file MP4/MOV/MKV/WebM langsung ke chat (maks 20 MB)",
        "",
        "Atau ketik /campaign saja, lalu ikuti langkahnya (video → brief).",
        "",
        "Opsi tambahan (segmen ketiga, pisahkan dengan ; ):",
        "clip_count=2; min_duration=20; max_duration=30; aspect_ratio=9:16; "
        "subtitle_language=en; banned_words=judi,scam; required_elements=produk x",
        "",
        "Perintah lain:",
        "/status: 5 kampanye terakhir",
        "/cancel: batalkan alur",
    ])


def _campaign_name(options: dict[str, Any]) -> str:
    name = str(options.get("name") or "").strip()

    if name == "":
        name = f"Campaign {datetime.now().strftime('%Y-%m-%d %H:%M')}"

    return name[:150]


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _megabytes(size: Any) -> str:
    """Format a byte count like PHP's round(bytes / 1024 / 1024, 1)."""
    try:
        value = float(size)
    except (TypeError, ValueError):
        value = 0.0

    return f"{value / 1024 / 1024:.1f}".rstrip("0").rstrip(".")


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _random_suffix(length: int) -> str:
    alphabet = string.ascii_letters + string.digits

    return "".join(random.choice(alphabet) for _ in range(length))
