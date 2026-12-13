"""Runtime configuration, mirroring config/services.php of the Laravel app.

Values come from the environment (systemd EnvironmentFile) with a dotenv fallback.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(os.environ.get("OMNICLIP_BASE_DIR", Path(__file__).resolve().parent.parent))
DATA_DIR = Path(os.environ.get("OMNICLIP_DATA_DIR", BASE_DIR / "data"))
CLIPS_DIR = DATA_DIR / "clips"
TEMP_DIR = DATA_DIR / "temp"
CAMPAIGN_SOURCES_DIR = DATA_DIR / "campaigns" / "sources"
SUBTITLE_DIR = DATA_DIR / "temp" / "subtitles"


def _load_dotenv() -> None:
    """Minimal .env loader. Existing environment variables win."""
    candidates = [BASE_DIR / ".env", Path.cwd() / ".env"]
    for path in candidates:
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        return


_load_dotenv()


def env(key: str, default: str | None = None) -> str:
    return os.environ.get(key, default) or ""


def env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, "") or default)
    except ValueError:
        return default


def env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, "") or default)
    except ValueError:
        return default


def env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class TelegramConfig:
    bot_token: str = field(default_factory=lambda: env("TELEGRAM_BOT_TOKEN"))
    chat_id: str = field(default_factory=lambda: env("TELEGRAM_CHAT_ID"))
    webhook_secret: str = field(default_factory=lambda: env("TELEGRAM_WEBHOOK_SECRET"))
    allowed_chat_ids: str = field(default_factory=lambda: env("TELEGRAM_ALLOWED_CHAT_IDS"))
    delete_local_after_upload: bool = field(
        default_factory=lambda: env_bool("TELEGRAM_DELETE_LOCAL_AFTER_UPLOAD", True)
    )
    max_upload_bytes: int = field(default_factory=lambda: env_int("TELEGRAM_MAX_UPLOAD_BYTES", 50 * 1024 * 1024))


@dataclass(frozen=True)
class Settings:
    app_url: str = field(default_factory=lambda: env("APP_URL", "http://localhost:8000"))
    api_token: str = field(default_factory=lambda: env("OMNICLIP_API_TOKEN"))
    retention_days: int = field(default_factory=lambda: env_int("CLIP_RETENTION_DAYS", 7))
    subtitle_timing_source: str = field(
        default_factory=lambda: env("SUBTITLE_TIMING_SOURCE", "whisper")
    )
    subtitle_ariaseta_editor: bool = field(
        default_factory=lambda: env_bool("SUBTITLE_ARIASETA_EDITOR", True)
    )
    ai_primary_provider: str = field(default_factory=lambda: env("AI_PRIMARY_PROVIDER", "ninerouter"))
    redis_url: str = field(default_factory=lambda: env("REDIS_URL", "redis://127.0.0.1:6379/0"))
    telegram: TelegramConfig = field(default_factory=TelegramConfig)

    # Providers
    groq_api_key: str = field(default_factory=lambda: env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: env("GROQ_WHISPER_MODEL", "whisper-large-v3"))
    openai_api_key: str = field(default_factory=lambda: env("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: env("OPENAI_WHISPER_MODEL", "whisper-1"))
    gemini_api_key: str = field(default_factory=lambda: env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: env("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    ariaseta_key: str = field(default_factory=lambda: env("ARIASETA_API_KEY"))
    ariaseta_base_url: str = field(
        default_factory=lambda: env("ARIASETA_BASE_URL", "https://router.ariaseta.com/v1/chat/completions")
    )
    ariaseta_model: str = field(default_factory=lambda: env("ARIASETA_MODEL", "deepseek-v4.1-flash:fast"))
    tokenrouter_key: str = field(default_factory=lambda: env("TOKENROUTER_API_KEY"))
    tokenrouter_base_url: str = field(
        default_factory=lambda: env("TOKENROUTER_BASE_URL", "https://api.tokenrouter.com/v1/chat/completions")
    )
    tokenrouter_model: str = field(
        default_factory=lambda: env("TOKENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017-free")
    )
    openrouter_key: str = field(default_factory=lambda: env("OPENROUTER_API_KEY"))
    openrouter_base_url: str = field(
        default_factory=lambda: env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1/chat/completions")
    )
    openrouter_model: str = field(
        default_factory=lambda: env("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    )
    xxnx_key: str = field(default_factory=lambda: env("XXNXROUTER_API_KEY"))
    xxnx_base_url: str = field(
        default_factory=lambda: env("XXNXROUTER_BASE_URL", "https://xxnxrouter.terlaluai.my.id/v1/chat/completions")
    )
    xxnx_model: str = field(default_factory=lambda: env("XXNXROUTER_MODEL", "fp/deepseek-v4.1-flash"))
    ninerouter_key: str = field(default_factory=lambda: env("NINEROUTER_API_KEY"))
    ninerouter_base_url: str = field(
        default_factory=lambda: env("NINEROUTER_BASE_URL", "http://100.95.29.35:20128/v1")
    )
    ninerouter_model: str = field(
        default_factory=lambda: env("NINEROUTER_MODEL", "xn-rt/fp/deepseek-v4.1-flash")
    )

    # Google Drive
    drive_client_id: str = field(default_factory=lambda: env("GOOGLE_DRIVE_CLIENT_ID"))
    drive_client_secret: str = field(default_factory=lambda: env("GOOGLE_DRIVE_CLIENT_SECRET"))
    drive_refresh_token: str = field(default_factory=lambda: env("GOOGLE_DRIVE_REFRESH_TOKEN"))
    drive_folder_id: str = field(default_factory=lambda: env("GOOGLE_DRIVE_FOLDER_ID"))
    drive_token_path: Path = field(
        default_factory=lambda: Path(env("GOOGLE_DRIVE_TOKEN_PATH", str(DATA_DIR / "google-drive-token.json")))
    )

    # n8n / YouTube
    n8n_base_url: str = field(default_factory=lambda: env("N8N_BASE_URL"))
    n8n_api_key: str = field(default_factory=lambda: env("N8N_API_KEY"))
    n8n_forward_url: str = field(default_factory=lambda: env("N8N_FORWARD_URL"))
    n8n_forward_secret: str = field(default_factory=lambda: env("N8N_FORWARD_SECRET"))
    n8n_forward_chat_ids: str = field(default_factory=lambda: env("N8N_FORWARD_CHAT_IDS"))
    youtube_api_key: str = field(default_factory=lambda: env("YOUTUBE_API_KEY"))

    # Binaries
    ffmpeg_bin: str = field(default_factory=lambda: env("FFMPEG_BIN", "ffmpeg"))
    ffprobe_bin: str = field(default_factory=lambda: env("FFPROBE_BIN", "ffprobe"))
    ytdlp_bin: str = field(default_factory=lambda: env("YTDLP_BIN", "yt-dlp"))
    ytdlp_proxy: str = field(default_factory=lambda: env("YTDLP_PROXY"))
    ffmpeg_proxy: str = field(default_factory=lambda: env("FFMPEG_PROXY"))


settings = Settings()


def ytdlp_proxy_args() -> list[str]:
    """Return yt-dlp proxy flags; empty when no proxy is configured."""
    proxy = (settings.ytdlp_proxy or "").strip()
    return ["--proxy", proxy] if proxy else []


def ffmpeg_proxy_env() -> dict[str, str] | None:
    """Environment that routes ffmpeg's HTTP reads through the proxy, if configured."""
    proxy = (settings.ffmpeg_proxy or "").strip()
    if not proxy:
        return None
    merged = dict(os.environ)
    merged.update(
        {
            "HTTP_PROXY": proxy,
            "HTTPS_PROXY": proxy,
            "http_proxy": proxy,
            "https_proxy": proxy,
        }
    )
    return merged

for directory in (DATA_DIR, CLIPS_DIR, TEMP_DIR, CAMPAIGN_SOURCES_DIR, SUBTITLE_DIR):
    directory.mkdir(parents=True, exist_ok=True)
