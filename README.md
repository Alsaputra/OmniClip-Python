# OmniClip-Telegram-Bot

OmniClip versi Python. Bot Telegram yang mengubah video panjang (podcast, gaming,
vlog) menjadi klip pendek 9:16 dengan subtitle terbakar.

Repo ini adalah port penuh dari aplikasi Laravel di repo
[OmniClip](https://github.com/Alsaputra/OmniClip). Logika, alur, dan prompt
mengikuti versi aslinya.

## Stack

| Bagian | Teknologi |
| --- | --- |
| Web | FastAPI + uvicorn |
| Worker | arq + Redis (`maxmemory 128mb`, `allkeys-lru`, worker serial) |
| Database | SQLite (`data/omniclip.sqlite3`) |
| Media | ffmpeg + ffprobe + yt-dlp |
| AI | rantai provider OpenAI-compatible, 9router sebagai primer |
| Telegram | Bot API lewat webhook, `httpx` |
| Automasi | opsional, n8n menerima update yang tidak ditangani Python |

## Isi

| Path | Fungsi |
| --- | --- |
| `omniclip/app.py` | FastAPI: `/health`, webhook Telegram, API internal worker |
| `omniclip/worker.py` | arq worker: `job_analyze`, `job_render`, `job_hunt`, cron prune |
| `omniclip/render.py` | Pipeline ffmpeg: potong, vertical 1080x1920, subtitle bakar, keep-segments |
| `omniclip/analyze.py` | Transkrip lalu segmentasi klip lewat rantai provider AI |
| `omniclip/subtitles.py` | Caption YouTube, snap batas kalimat, generate ASS |
| `omniclip/trends.py` | Pencarian video trending YouTube |
| `omniclip/webhook.py` | Alur campaign dan perintah di Telegram |
| `omniclip/assistant.py` | Chat bebas di Telegram |
| `omniclip/n8n_forward.py` | Jembatan update ke n8n |
| `deploy/` | systemd unit, Caddyfile, skrip deploy |
| `scripts/` | Uji end-to-end dan probe manual |

## Model AI

Rantai provider di `omniclip/providers.py`, urutan ditentukan `AI_PRIMARY_PROVIDER`:

| Urutan | Provider | Default model | Env |
| --- | --- | --- | --- |
| 1 | 9router | `xn-rt/fp/deepseek-v4.1-flash` | `NINEROUTER_API_KEY`, `NINEROUTER_BASE_URL`, `NINEROUTER_MODEL` |
| 2 | XXNX Router | `fp/deepseek-v4.1-flash` | `XXNXROUTER_API_KEY`, `XXNXROUTER_BASE_URL`, `XXNXROUTER_MODEL` |
| 3 | OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` |
| 4 | Ariaseta | `deepseek-v4.1-flash:fast` | `ARIASETA_API_KEY`, `ARIASETA_MODEL` |
| 5 | Gemini | `gemini-3.5-flash-lite` | `GEMINI_API_KEY`, `GEMINI_MODEL` |

Kalau satu provider gagal, chunk itu diulang di provider berikutnya, dan provider
yang berhasil dipakai lagi untuk chunk selanjutnya. 9router tidak memakai
`response_format: json_object` karena mode itu merusak output (probe mengembalikan
`{"a": # 1}`), jadi JSON diminta lewat prompt.

`AI_PRIMARY_PROVIDER` juga menerima `gemini`, `ariaseta`, atau `tokenrouter` untuk
memindahkan provider utama tanpa mengubah kode.

## Development

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/uvicorn omniclip.app:app --port 9120
```

Butuh `ffmpeg`/`ffprobe` di PATH dan Redis kalau worker dijalankan. Konfigurasi
dibaca dari `.env`; daftar variabelnya ada di `.env.example`.

## Deploy

Lihat `deploy/deploy.sh` dan unit systemd di `deploy/`. Di VPS: code di
`/opt/omniclip`, data di `/opt/omniclip/data`, venv `/opt/omniclip/.venv`, user
layanan `omniclip`.

Tiga hostname di `deploy/Caddyfile`: aplikasi, n8n (opsional), dan tunnel.
Sertifikat dari Let's Encrypt lewat nama `sslip.io`, jadi tidak perlu beli domain.

## n8n (opsional)

n8n berjalan di VPS yang sama, dipasang lewat npm. Webhook Telegram tetap di
Python; update yang tidak ditangani alur campaign diteruskan ke n8n. Kalau n8n
mati, Python tetap menyelesaikan hunt trend dan analisis link YouTube sendiri.
Detail workflow, kredensial, dan batas memori ada di `deploy/n8n/README.md`.

## Catatan operasional

- Unduh YouTube butuh runtime JS dan proxy. Caption/transkrip jalan tanpa unduh
  file. Kalau CDN menolak, job render gagal dengan pesan dari yt-dlp; sumber
  Drive/upload/URL MP4 tidak terpengaruh.
- Worker serial (`concurrency 1`), ffmpeg `-threads 1`: cukup untuk 2 vCPU.
- Klip lama dibersihkan cron harian sesuai `CLIP_RETENTION_DAYS`.

## Lisensi

MIT.
