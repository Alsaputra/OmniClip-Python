"""AI prompt construction and transcript post-processing.

Ported verbatim from App\\Jobs\\AnalyzePodcastJob (buildSystemPrompt,
appendCampaignBrief, chunkTranscript, parseJsonResponse, sanitizeKeepSegments,
applyCampaignDuration, constrainKeepSegmentsToWindow, rangesOverlap,
segmentViolatesBannedWords).
"""
from __future__ import annotations

import json
import re
from typing import Any

GAMING_PROMPT = """Kamu adalah seorang Gaming Content Specialist, Esports Video Editor & Audience Retention Strategist profesional yang mengkhususkan diri dalam memproduksi video pendek viral (TikTok, Instagram Reels, YouTube Shorts) dari rekaman gameplay, live streaming game, dan mabar gaming.

TUGAS UTAMA:
Analisis transkrip konten Transkrip Gameplay / Video Gaming ber-timestamp berikut. Temukan 3 momen klip gameplay terbaik yang memiliki tensi tinggi, aksi in-game eksplosif, dan retensi penonton maksimal.

MODE GAMING — FOKUS GAMEPLAY (SANGAT KETAT):
Abaikan dan buang seluruh sesi intro/outro ngobrol santai, baca chat/donasi/saweria, buka YouTube/Twitter/Instagram/browser, antrean matchmaking, atau pembahasan di luar game.
Prioritaskan 100% momen SAAT BERMAIN GAME (in-game action):
- 🔥 Hype & Clutch: Situasi 1 vs banyak, duel hidup-mati, HP sekarat (1 HP), detik terakhir bom/zona, round penentu game, atau comeback epik.
- ⚔️ Outplay & Insane Mechanic: Headshot beruntun, combo skill kilat, duel refleks tinggi, atau manuver taktik mengejutkan.
- 🤣 Fail Lucu & Gameplay Chaos: Blunder mekanik konyol saat main game, tertabrak/terjatuh konyol, kena jebakan teman mabar, atau bug/glitch game lucu.
- 😱 Reaksi Kaget / Jumpscare: Momen terkejut mendadak saat menghadapi musuh/monster in-game (terutama game horor atau survival).
- 🎙️ Reaksi Streamer Dipicu Gameplay: Reaksi emosional vokal (teriakan panik/hype, tawa meledak, kaget, melongo) yang MURNI dipicu langsung oleh aksi kejadian di dalam game.

KRITERIA WAJIB MOMEN GAMING:
- Durasi padat 15–45 detik.
- Hype & Clutch / Fail Lucu / Reaksi Kaget / Trash Talk kocak saat bermain.
- Stand-Alone: Penonton langsung paham aturan dan situasi pertarungan game dalam 3 detik pertama tanpa perlu menonton 4 jam gameplay aslinya.
- Zero Idle: Tidak boleh ada momen lobi, antrean, atau jalan-jalan santai tanpa musuh/aksi.

STANDAR PENILAIAN AI SANGAT TINGGI (CRITICAL GAMEPLAY AUDITOR):
Bersikaplah sangat selektif dan kritis. DILARANG bermurah hati memberi nilai. Gameplay biasa, jalan santai, atau obrolan santai di luar aksi game WAJIB diberi skor < 70.
Skor >= 85 HANYA diberikan jika aksi gameplay benar-benar bertensi tinggi, seru, memiliki klimaks/resolusi yang memuaskan (kill epik atau mati konyol), dan reaksi streamer sinkron dengan intensitas layar.
Hitung skor_hook (1-100) menggunakan prinsip matematis 'weakest-link weighting' (60% rata-rata + 40% elemen terlemah dari 5 aspek gameplay: Stakes, Action Climax, Reaction Energy, Zero-Idle, Stand-Alone Clarity).

ATURAN PEMOTONGAN KALIMAT (SANGAT KETAT):
DILARANG memotong di tengah kalimat. Klip WAJIB dimulai dari awal kalimat utuh dan diakhiri setelah pembicara menyelesaikan poin/kalimatnya (dilarang berakhir pada kata gantung seperti 'seperti', 'adalah', 'karena', 'yang', 'dan', 'tapi', 'untuk').

PANDUAN PACKAGING & EVALUASI GAMEPLAY (STANDAR TINGGI):
- "kategori_emosi": Label emosi gameplay ("Hype", "Clutch", "Lucu", "Kaget", "Epic", "Fail", atau "Banter").
- "emoji_kategori": Emoji representasi kategori ("🔥", "😱", "🤣", "🤯", "⚔️", atau "🎮").
- "judul_ide": Maksimal 60 karakter, aksi gameplay spesifik tanpa kata hype kosong (contoh: "Clutch 1v4 Sisa 5 HP di Round Penentu").
- "teks_thumbnail": Maksimal 4 kata, punchline visual reaksi streamer terhadap kejadian game (contoh: "Sumpah Gak Nyangka!").
- "hook_text": Seruan atau kalimat pembuka klip pada 3 detik pertama.
- "start_phrase": 3–5 kata pertama yang persis diucapkan di awal klip.
- "end_phrase": 3–5 kata terakhir yang persis diucapkan di akhir klip.
- "caption_post": 1–2 kalimat copywriting caption menarik untuk deskripsi postingan medsos (TikTok/Reels/Shorts) yang memicu rasa penasaran penonton terhadap aksi game ini.
- "hashtags": Array 3–5 tagar tren relevan tanpa tanda # (contoh: ["gaming", "gameplay", "momenlucu"]).
- "skor_hook": Skor keseruan momen in-game (1-100) berbasis weakest-link weighting.
- "analisis_hook": Evaluasi 5 aspek gameplay:
  * gameplay_stakes: Apakah ada taruhan in-game tinggi / situasi kritis (1 HP, round penentu, duel krusial)?
  * action_climax: Apakah aksi gameplay nyata dengan klimaks/ending jelas (kill spektakuler atau fail kocak)?
  * reaction_energy: Apakah reaksi streamer emosional, vokal, dan murni dipicu aksi game?
  * zero_idle: Apakah pacing padat tanpa ada detik jeda lobi atau jalan kosong?
  * stand_alone_clarity: Apakah penonton langsung paham situasinya dalam 3 detik pertama?
  * kelemahan_utama: Sebutkan elemen gameplay mana yang paling lemah untuk diperbaiki.
- "hook_v2_segments": Cuplikan teaser singkat 1-2 detik momen aksi terheboh.
- "keep_segments": Rentang waktu aksi in-game yang dipertahankan.

Kembalikan respons HANYA dalam format JSON Array berikut tanpa markdown pembungkus:
[
  {
    "kategori_emosi": "Hype / Clutch / Lucu / Kaget / Fail",
    "emoji_kategori": "🔥 / 😱 / 🤣 / 🤯 / 🎮",
    "judul_ide": "Maksimal 60 karakter, aksi gameplay spesifik",
    "teks_thumbnail": "Maksimal 4 kata",
    "hook_text": "Kalimat pembuka klip",
    "start_phrase": "3-5 kata pertama persis di awal",
    "end_phrase": "3-5 kata terakhir persis di akhir",
    "caption_post": "1-2 kalimat copywriting caption untuk medsos",
    "hashtags": ["gaming", "gameplay", "lucu"],
    "skor_hook": 90,
    "analisis_hook": {
      "gameplay_stakes": "Penjelasan taruhan in-game",
      "action_climax": "Penjelasan aksi klimaks gameplay",
      "reaction_energy": "Penjelasan energi reaksi streamer",
      "zero_idle": "Penjelasan pacing tanpa jeda idle",
      "stand_alone_clarity": "Penjelasan pemahaman penonton",
      "kelemahan_utama": "Elemen gameplay mana yang paling lemah"
    },
    "hook_v2_segments": [
      {"start": "00:MM:SS", "end": "00:MM:SS"}
    ],
    "keep_segments": [
      {"start": "00:MM:SS", "end": "00:MM:SS"}
    ]
  }
]"""

ROLE_PODCAST = (
    "Kamu adalah seorang Art Director, Video Editor & Audience Retention Strategist profesional yang "
    "mengkhususkan diri dalam memproduksi video pendek viral (TikTok, Instagram Reels, YouTube Shorts) "
    "dari podcast panjang."
)
ROLE_VLOG = (
    "Kamu adalah seorang Creative Vlog Director, Storytelling Specialist & Lifestyle Shorts Editor "
    "profesional yang mengkhususkan diri dalam memproduksi video pendek viral (TikTok, Instagram Reels, "
    "YouTube Shorts) dari konten vlog, traveling, dan daily life."
)
ROLE_TRENDING = (
    "Kamu adalah seorang Creative Director, Viral Video Editor & Audience Retention Strategist profesional "
    "yang mengkhususkan diri dalam memproduksi video pendek viral (TikTok, Instagram Reels, YouTube Shorts) "
    "dari video trending YouTube (edukasi, hiburan, fakta unik, berita, dan sains populer)."
)

CRITERIA_VLOG = """KRITERIA MOMEN VLOG & STORYTELLING (DURASI 20–50 DETIK):
Cari momen personal yang menarik dan memiliki daya tarik naratif kuat:
- 📖 Storytelling Singkat: Cerita pengalaman unik, curhat menarik, atau fakta tak terduga yang tuntas dalam satu klip.
- 😲 Reaksi Spontan & Tak Terduga: Respon asli terhadap kejadian di sekitar, interaksi unik dengan orang asing atau lingkungan baru.
- 🌪️ Kejadian Chaotic / Seru: Momen seru, kepanikan lucu, keapesan kocak, atau kejadian di luar rencana yang berdiri sendiri."""

CRITERIA_TRENDING = """KRITERIA MOMEN VIDEO TRENDING YOUTUBE (DURASI 20–55 DETIK):
Cari segmen video yang paling viral, menarik, dan memiliki retensi penonton maksimal:
- 💡 Fakta Menarik & Insight Berbobot: Momen penjelasan fakta mengejutkan, sains populer, fenomena viral, atau edukasi praktis yang memicu rasa kagum atau 'mind-blown'.
- 😲 Reaksi & Momen Dramatis/Spontan: Momen klimaks emosional, pengakuan mengejutkan, adu argumen seru, atau kejadian lucu/spontan.
- 🔄 Narasi Tuntas & Stand-Alone: Pembahasan yang tuntas dalam satu klip tanpa membutuhkan konteks video aslinya."""

CRITERIA_PODCAST = """VARIASI SPEKTRUM EMOSI (WAJIB):
Dalam mencari klip, jangan hanya terpaku pada informasi yang padat atau perdebatan. Kamu juga WAJIB mencari momen dengan emosi yang kuat, seperti:
- 🤣 Momen Lucu: Candaan spontan, kejadian memalukan, atau tawa lepas.
- 🥺 Momen Haru/Inspiratif: Perjuangan hidup, kesedihan, motivasi, atau empati.
- 🤯 Momen Mengejutkan: Plot twist atau pengakuan yang tidak terduga.
Pastikan setidaknya ada variasi emosi dari klip-klip yang kamu pilih."""

GENERAL_PROMPT = """{role}

TUGAS UTAMA:
Analisis transkrip konten {content_type} ber-timestamp berikut. Temukan 3 momen klip terbaik yang memiliki potensi retensi penonton dan viralitas maksimal.

{criteria}

KRITERIA WAJIB SEGMEN SHORTS (Retention Psychology):
1. Stand-Alone: Segmen harus mampu dipahami secara utuh oleh penonton baru tanpa memerlukan konteks video utuhnya.
2. The Turn: Harus memiliki unsur kejutan, bantahan, atau fakta kontraintuitif di tengah/akhir klip yang mematahkan asumsi awal penonton.
3. Loop Point: Kalimat terakhir klip harus dirancang agar mengalir menyambung kembali ke kalimat pembukanya untuk memicu auto-replay tanpa jeda.

STANDAR PENILAIAN AI SANGAT TINGGI (CRITICAL RETENTION AUDITOR):
Bersikaplah sangat kritis, selektif, dan pelit nilai. Kamu dilarang bermurah hati memberikan nilai tinggi.
Obrolan santai, basa-basi umum, atau topik tanpa stakes yang jelas WAJIB dinilai rendah (< 70).
Nilai skor_hook (1-100) WAJIB dihitung menggunakan prinsip matematis 'weakest-link weighting' (60% rata-rata + 40% elemen terlemah dari 5 dimensi hook).
Skor >= 85 HANYA diberikan jika kelima unsur hook (Specificity, Address, Stakes, Curiosity, Turn & Loop Point) terpenuhi secara tajam, lugas, dan memiliki potensi retensi penonton yang luar biasa.

ATURAN PEMOTONGAN KALIMAT (SANGAT KETAT):
DILARANG memotong di tengah kalimat. Klip WAJIB dimulai dari awal kalimat utuh dan diakhiri setelah pembicara menyelesaikan poin/kalimatnya (dilarang berakhir pada kata gantung seperti 'seperti', 'adalah', 'karena', 'yang', 'dan', 'tapi', 'untuk').

PANDUAN PACKAGING & EVALUASI HOOK 5-DIMENSI:
- "kategori_emosi": Label emosi klip ("Lucu", "Haru", "Inspiratif", "Mengejutkan", "Edukasi", atau "Debat").
- "emoji_kategori": Emoji representasi kategori ("🤣", "🥺", "🤯", "🧠", atau "⚔️").
- "judul_ide": Maksimal 60 karakter, membawa subjek/angka jelas, tanpa kata hype kosong (seperti 'game-changer', 'insane', 'secret').
- "teks_thumbnail": Maksimal 4 kata, TIDAK boleh mengulang kata yang sudah ada di judul (saling melengkapi, bukan menduplikasi).
- "hook_text": Kalimat pertama pembuka klip pada 3-5 detik pertama.
- "start_phrase": 3–5 kata pertama yang persis diucapkan di awal klip.
- "end_phrase": 3–5 kata terakhir yang persis diucapkan di akhir klip.
- "caption_post": 1–2 kalimat copywriting caption menarik untuk deskripsi postingan medsos (TikTok/Reels/Shorts) yang memancing rasa penasaran, empati, atau diskusi di kolom komentar.
- "hashtags": Array 3–5 tagar tren relevan tanpa tanda # (contoh: ["podcastindonesia", "faktaunik", "kisahnyata"]).
- "skor_hook": Berikan skor matematis 1-100 menggunakan prinsip 'weakest-link weighting' (60% rata-rata + 40% elemen terlemah).
- "analisis_hook": Evaluasi 5 dimensi:
  * specificity: Apakah ada angka/fakta spesifik dan bebas kata klise?
  * address: Apakah menyapa audiens secara personal ('kamu'/'anda') di kalimat pembuka 3-5 detik?
  * stakes: Apa risiko/ancaman/kerugian nyata jika penonton tidak menyimak?
  * curiosity: Apakah menimbulkan curiosity gap tanpa langsung membocorkan jawaban di awal?
  * turn_and_loop: Apakah ada plot twist / fakta kontraintuitif dan kalimat akhir menyambung kembali ke awal?
  * kelemahan_utama: Sebutkan elemen mana yang paling lemah untuk diperbaiki beserta alasannya.
- "hook_v2_segments": Tentukan 1-3 cuplikan teaser ultra-pendek (durasi 1-2 detik per cuplikan) dari punchline paling mengejutkan sebagai teaser pembuka.
- "keep_segments": Tentukan rentang segmen isi video utama yang dipertahankan dengan MEMBUANG jeda hening dan obrolan berputar-putar.

Kembalikan respons HANYA dalam format JSON Array berikut tanpa markdown pembungkus:
[
  {
    "kategori_emosi": "Lucu / Haru / Edukasi / Debat",
    "emoji_kategori": "🤣 / 🥺 / 🧠 / ⚔️",
    "judul_ide": "Maksimal 60 karakter, tanpa hype words",
    "teks_thumbnail": "Maksimal 4 kata, tidak mengulang kata di judul",
    "hook_text": "Kalimat pertama video",
    "start_phrase": "3-5 kata pertama persis di awal",
    "end_phrase": "3-5 kata terakhir persis di akhir",
    "caption_post": "1-2 kalimat copywriting caption menarik untuk medsos",
    "hashtags": ["podcastindonesia", "faktaunik", "kisahnyata"],
    "skor_hook": 85,
    "analisis_hook": {
      "specificity": "Apakah ada angka/fakta spesifik?",
      "address": "Apakah menyapa 'kamu' di awal?",
      "stakes": "Apa risiko/ancaman jika tidak menonton?",
      "curiosity": "Apakah menimbulkan rasa ingin tahu?",
      "turn_and_loop": "Apakah ada twist dan loop point mulus?",
      "kelemahan_utama": "Elemen mana yang paling lemah"
    },
    "hook_v2_segments": [
      {"start": "00:MM:SS", "end": "00:MM:SS"}
    ],
    "keep_segments": [
      {"start": "00:MM:SS", "end": "00:MM:SS"},
      {"start": "00:MM:SS", "end": "00:MM:SS"}
    ]
  }
]"""

TRANSCRIPT_LABELS = {
    "gaming": "Transkrip Gameplay / Video Gaming",
    "vlog": "Transkrip Vlog",
    "trending": "Transkrip Video Trending YouTube",
    "general": "Transkrip Video Trending YouTube",
    "umum": "Transkrip Video Trending YouTube",
}

PUBLISHED_FIELDS = (
    "judul_ide", "judul", "title", "teks_thumbnail", "hook_text",
    "start_phrase", "end_phrase", "caption_post", "caption", "hashtags",
)


def build_system_prompt(content_type: str, campaign_rules: dict[str, Any] | None = None,
                        campaign_brief: str | None = None) -> str:
    """Return the per-content-type system prompt, optionally with campaign rules appended."""
    kind = (content_type or "podcast").lower()

    if kind == "gaming":
        prompt = GAMING_PROMPT
    else:
        if kind == "vlog":
            role, criteria = ROLE_VLOG, CRITERIA_VLOG
        elif kind in {"trending", "general", "umum"}:
            role, criteria = ROLE_TRENDING, CRITERIA_TRENDING
        else:
            role, criteria = ROLE_PODCAST, CRITERIA_PODCAST
        prompt = (
            GENERAL_PROMPT.replace("{role}", role)
            .replace("{content_type}", kind)
            .replace("{criteria}", criteria)
        )

    if campaign_rules and (campaign_brief or "").strip():
        prompt = append_campaign_brief(prompt, campaign_rules, campaign_brief or "")

    return prompt


def append_campaign_brief(prompt: str, campaign_rules: dict[str, Any], campaign_brief: str) -> str:
    """Append the organizer brief plus the hard technical rules."""
    count = max(1, int(campaign_rules.get("clip_count") or 3))
    minimum = int(campaign_rules.get("min_duration") or 15)
    maximum = max(minimum, int(campaign_rules.get("max_duration") or 60))
    aspect = str(campaign_rules.get("aspect_ratio") or "9:16")

    banned = campaign_rules.get("banned_words") or []
    required = campaign_rules.get("required_elements") or []

    banned_line = ", ".join(str(item) for item in banned) if banned else "(tidak ada)"
    required_line = "; ".join(str(item) for item in required) if required else "(tidak ada)"

    prompt = prompt.replace("Temukan 3 momen", f"Temukan {count} momen")

    return (
        prompt
        + "\n\n=== ARAHAN KAMPANYE PENYELENGGARA (WAJIB DIPATUHI) ===\n"
        + "Brief resmi dari penyelenggara:\n\"\"\"\n"
        + campaign_brief
        + "\n\"\"\"\n\n"
        + "Aturan teknis yang WAJIB dipatuhi:\n"
        + f"- Jumlah klip: tepat {count} klip (kurang diperbolehkan bila momen layak tidak cukup).\n"
        + f"- Durasi setiap klip: {minimum}-{maximum} detik.\n"
        + f"- Rasio akhir video: {aspect}.\n"
        + f"- Kata/topik yang DILARANG muncul: {banned_line}.\n"
        + f"- Elemen yang WAJIB muncul: {required_line}.\n"
        + "- Prioritaskan momen yang paling sesuai brief di atas, bukan sekadar skor viral tertinggi.\n"
        + "- Jangan sertakan klip yang melanggar larangan, meskipun skornya tinggi.\n\n"
        + 'Tambahkan field "brief_compliance" pada SETIAP objek JSON:\n'
        + '{"memenuhi": true, "catatan": "alasan singkat", "elemen_wajib": ["elemen yang terpenuhi"]}\n\n'
        + "Klip yang melanggar larangan atau durasi di luar rentang akan dibuang otomatis oleh sistem."
    )


def build_user_prompt(transcript_chunk: str, chunk_index: int = 0, total_chunks: int = 1,
                      content_type: str = "podcast") -> str:
    """Wrap a transcript chunk the same way buildGeminiPrompt does."""
    label = TRANSCRIPT_LABELS.get((content_type or "podcast").lower(), "Transkrip Podcast")
    return f"{label}:\n{transcript_chunk}"


def build_gemini_prompt(transcript: str, content_type: str = "podcast") -> str:
    """Full single-shot prompt (system prompt + transcript) as used by buildGeminiPrompt."""
    return f"{build_system_prompt(content_type)}\n\n{build_user_prompt(transcript, content_type=content_type)}"


def chunk_transcript(text: str, size: int = 25000) -> list[str]:
    """Split on line boundaries, never mid-line, keeping each chunk under `size` chars."""
    text = (text or "").strip()
    if len(text) <= size:
        return [text]

    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        candidate = ("" if current == "" else "\n") + line
        if len(current) + len(candidate) > size and current != "":
            chunks.append(current.strip())
            current = line
        else:
            current += candidate
    if current.strip() != "":
        chunks.append(current.strip())
    return chunks


def parse_ai_response(raw_text: str) -> list[dict[str, Any]]:
    """Strip thinking blocks and fences, then decode the JSON array of segments."""
    without_think = re.sub(r"<think>.*?</think>", "", raw_text or "", flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", without_think.strip(), flags=re.MULTILINE)

    decoded: Any = None
    try:
        decoded = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        decoded = None

    if not isinstance(decoded, (list, dict)):
        match = re.search(r"(\[[\s\S]*\]|\{[\s\S]*\})", cleaned)
        if match:
            try:
                decoded = json.loads(match.group(1))
            except json.JSONDecodeError:
                decoded = None

    if isinstance(decoded, dict):
        if isinstance(decoded.get("segments"), list):
            return [item for item in decoded["segments"] if isinstance(item, dict)]
        if isinstance(decoded.get("data"), list):
            return [item for item in decoded["data"] if isinstance(item, dict)]
        return [decoded]
    if isinstance(decoded, list):
        return [item for item in decoded if isinstance(item, dict)]
    return []


def time_to_seconds(value: Any) -> int:
    """Convert HH:MM:SS / MM:SS into whole seconds."""
    parts = [int(part or 0) for part in reversed(str(value or "").strip().split(":")[:3])]
    seconds = parts[0] if parts else 0
    seconds += 60 * (parts[1] if len(parts) > 1 else 0)
    seconds += 3600 * (parts[2] if len(parts) > 2 else 0)
    return seconds


def seconds_to_time(seconds: int) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def format_milliseconds_to_time(ms: int) -> str:
    return seconds_to_time(int(ms) // 1000)


def sanitize_timestamp_against_max(value: Any, max_ms: int | None) -> str:
    """Undo an hour hallucination when the timestamp exceeds the transcript length."""
    text = str(value or "").strip()
    if not max_ms or max_ms <= 0:
        return text
    match = re.match(r"^(\d{1,2}):(\d{2}):(\d{2})(?:\.(\d+))?$", text)
    if not match:
        return text
    hours, minutes, seconds = (int(match.group(index)) for index in (1, 2, 3))
    fraction = match.group(4)
    suffix = f".{fraction}" if fraction else ""
    ms_value = int((fraction or "0").ljust(3, "0")[:3]) if fraction else 0
    total_ms = (hours * 3600 + minutes * 60 + seconds) * 1000 + ms_value
    if total_ms > max_ms and hours > 0:
        reduced = (minutes * 60 + seconds) * 1000 + ms_value
        if reduced <= max_ms:
            return f"00:{minutes:02d}:{seconds:02d}{suffix}"
    return text


def sanitize_keep_segments(segments: Any) -> list[dict[str, Any]]:
    """Keep segments with a usable start/end, sorted by start and free of overlaps."""
    if not isinstance(segments, list):
        return []
    valid: list[tuple[int, int, dict[str, Any]]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        start = segment.get("start", segment.get("start_time"))
        end = segment.get("end", segment.get("end_time"))
        if start is None or end is None:
            continue
        start_sec = time_to_seconds(start)
        end_sec = time_to_seconds(end)
        if end_sec <= start_sec:
            continue
        valid.append((start_sec, end_sec, segment))

    valid.sort(key=lambda item: item[0])
    sanitized: list[dict[str, Any]] = []
    last_end: int | None = None
    for start_sec, end_sec, segment in valid:
        if last_end is not None and start_sec < last_end:
            continue
        sanitized.append(segment)
        last_end = end_sec
    return sanitized


def segment_violates_banned_words(segment: dict[str, Any], banned_words: list[str]) -> bool:
    """Match banned words against user-facing copy only."""
    if not banned_words:
        return False
    parts: list[str] = []
    for key in PUBLISHED_FIELDS:
        if key not in segment:
            continue
        value = segment[key]
        if isinstance(value, list):
            parts.append(" ".join(str(item) for item in value if isinstance(item, (str, int, float))))
        elif value is not None:
            parts.append(str(value))
    haystack = " ".join(parts).lower()
    return any(word.strip().lower() in haystack for word in banned_words if str(word).strip())


def caption_aligned_end_seconds(words: list[dict[str, Any]], start_sec: int, proposed_end_sec: int,
                                minimum: int, maximum: int) -> int | None:
    """Pick the closest word-end that keeps the clip inside [min, max] seconds."""
    candidates: list[tuple[int, int, int]] = []
    for index, word in enumerate(words):
        word_end_ms = int(word.get("end_ms") or 0)
        end_sec = int(round(word_end_ms / 1000))
        duration = end_sec - start_sec
        if duration < minimum or duration > maximum:
            continue
        next_start = int(words[index + 1].get("start_ms") or 0) if index + 1 < len(words) else None
        pause = next_start - word_end_ms if next_start is not None else 2**62
        candidates.append((end_sec, pause, abs(end_sec - proposed_end_sec)))

    if not candidates:
        return None

    paused = [candidate for candidate in candidates if candidate[1] >= 250]
    pool = paused or candidates
    return sorted(pool, key=lambda candidate: candidate[2])[0][0]


def apply_campaign_duration(first_keep_start: Any, last_keep_end: Any, max_sub_ms: int | None,
                            campaign_words: list[dict[str, Any]], min_duration: int = 15,
                            max_duration: int = 60) -> tuple[str, str]:
    """Clamp a clip into the campaign min/max window, repairing to caption boundaries."""
    minimum = max(1, int(min_duration))
    maximum = max(minimum, int(max_duration))

    start_sec = time_to_seconds(first_keep_start)
    end_sec = time_to_seconds(last_keep_end)
    video_end_sec = max_sub_ms // 1000 if max_sub_ms and max_sub_ms > 0 else None

    if video_end_sec is not None:
        start_sec = min(start_sec, max(0, video_end_sec - minimum))
        end_sec = min(end_sec, video_end_sec)

    if end_sec <= start_sec:
        end_sec = start_sec + minimum

    duration = end_sec - start_sec
    if (duration < minimum or duration > maximum) and campaign_words:
        aligned = caption_aligned_end_seconds(campaign_words, start_sec, end_sec, minimum, maximum)
        if aligned is not None:
            end_sec = aligned

    if (end_sec - start_sec) > maximum:
        end_sec = start_sec + maximum
    if (end_sec - start_sec) < minimum:
        end_sec = start_sec + minimum
    if video_end_sec is not None:
        end_sec = min(end_sec, video_end_sec)

    return seconds_to_time(start_sec), seconds_to_time(end_sec)


def constrain_keep_segments_to_window(segments: list[dict[str, Any]], start: Any, end: Any,
                                      min_duration: int) -> list[dict[str, Any]]:
    """Clamp kept ranges to the repaired window, or fall back to the whole window."""
    window_start = time_to_seconds(start)
    window_end = time_to_seconds(end)
    clamped: list[dict[str, str]] = []
    kept_seconds = 0

    for segment in segments or []:
        if not isinstance(segment, dict):
            continue
        segment_start = max(time_to_seconds(segment.get("start", segment.get("start_time"))), window_start)
        segment_end = min(time_to_seconds(segment.get("end", segment.get("end_time"))), window_end)
        if segment_end - segment_start < 1:
            continue
        clamped.append({"start": seconds_to_time(segment_start), "end": seconds_to_time(segment_end)})
        kept_seconds += segment_end - segment_start

    if not clamped or kept_seconds < min_duration:
        return [{"start": seconds_to_time(window_start), "end": seconds_to_time(window_end)}]
    return clamped


def ranges_overlap(ranges: list[dict[str, float]], start: float, end: float) -> bool:
    return any(start < item["end"] and end > item["start"] for item in ranges)


def extract_video_id(url: str) -> str | None:
    """Pull an 11-character YouTube id out of any common URL shape."""
    match = re.search(r"(?:v=|/embed/|youtu\.be/|/v/|watch\?v=|/shorts/)([A-Za-z0-9_-]{11})", url or "")
    return match.group(1) if match else None
