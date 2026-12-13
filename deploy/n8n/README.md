# n8n (OmniClip Telegram Router)

n8n 2.50.9, native npm install, listening on `127.0.0.1:5678`, exposed by Caddy at
`https://n8n.43.173.53.207.sslip.io`.

## Kenapa n8n

Telegram hanya boleh punya satu webhook. Itu tetap diarahkan ke Python
(`/api/telegram/webhook`). Update yang tidak ditangani alur campaign (link YouTube
di luar campaign, perintah `trend`/`hunt`/`cari`, chat umum) diteruskan oleh
`omniclip/n8n_forward.py` ke webhook n8n `POST /webhook/omniclip-telegram`.

```
Telegram -> Python webhook --(handled:false)--> n8n webhook -> node sesuai teks
```

Kalau n8n mati atau menolak request, Python tidak melempar updatenya: hunt trend
dijalankan worker (`job_hunt`) dan link YouTube dianalisis langsung, lalu pengguna
tetap dapat balasan. Ini diuji di `tests/test_webhook.py`.

## Workflow

`deploy/n8n/omniclip-telegram-router.json`, nama "OmniClip Telegram Router",
7 node:

| Node | Fungsi |
| --- | --- |
| OmniClip Forward | Webhook penerima, path `omniclip-telegram` |
| Route | Switch: callback render, `^(hunt\|trend\|cari)`, sisanya |
| Request Render | `POST /api/render-clip` (kredensial header) |
| Answer Callback | Jawab callback Telegram |
| Hunt Trends | `POST /api/hunt-trends` |
| Queue Video | `POST /api/process-video` |
| Confirm Queued | Balas konfirmasi di chat |

Kredensial n8n: `OmniClip Bot` (telegramApi) dan `OmniClip API Token`
(httpHeaderAuth, Bearer). Nilainya diambil dari `/opt/omniclip/.env`, tidak
pernah ditulis ke repo.

Login editor: `admin@omniclip.local`, password di `/opt/n8n/.admin-password`
(mode 600, root). Ganti lewat UI n8n setelah login pertama.

## Akses

| URL | Isi |
| --- | --- |
| `https://n8n.43.173.53.207.sslip.io/` | Editor workflow |
| `https://n8n.43.173.53.207.sslip.io/webhook/*` | Ditutup Caddy, balas 404 |

Path webhook hanya dipakai lewat loopback (`http://127.0.0.1:5678`). Caddy
menolak `/webhook/*`, `/webhook-test/*`, `/webhook-waiting/*` dari internet supaya
orang luar tidak bisa memicu render atau pesan Telegram.

## Verifikasi yang sudah dijalankan

| Uji | Hasil |
| --- | --- |
| `/healthz` lokal 5678 | 200 |
| Editor lewat HTTPS | 200, cert `CN=n8n.43.173.53.207.sslip.io` sampai 13 Mar 2027 |
| Webhook dari internet | 404 (tertutup) |
| Webhook dari loopback | 200 |
| `trend gaming` dari chat asli | Python `handled:false`, eksekusi n8n `success`, `Hunt Trends` 200 |
| Link YouTube dari chat asli | Python `handled:false`, node Queue Video + Confirm Queued `ok`, job analisis selesai 14 sampai 21 detik |
| Kredensial API | `POST /api/process-video` 401 tanpa token, 200 dengan token |
| `trend` saat n8n mati | worker `job_hunt` jalan, balasan tetap terkirim |

Eksekusi n8n menyimpan header yang diteruskan, termasuk `X-Omniclip-Secret`.
Retensi bawaan 168 jam (sukses) dan 336 jam (gagal), jadi log dibersihkan sendiri.
Data verifikasi sudah dihapus manual setelah pengujian.

## File di VPS

| Path | Isi |
| --- | --- |
| `/opt/n8n/.npm-global` | paket n8n |
| `/opt/n8n/.n8n` | database + kredensial terenkripsi |
| `/opt/n8n/.env` | konfigurasi (mode 600, milik `n8n`) |
| `/opt/n8n/.admin-password` | password editor (mode 600, root) |
| `/etc/systemd/system/omniclip-n8n.service` | unit, `MemoryMax=700M`, `CPUQuota=60%` |

## Batasan box

VPS 2 vCPU / 2 GB. n8n butuh sekitar 450 MB saat idle. Swap 3.5 GB sudah aktif
(`/swap.img`, `/swapfile`, `/swapmore`) dan worker ffmpeg tetap serial.

## Variabel .env OmniClip yang dipakai

| Variabel | Nilai |
| --- | --- |
| `N8N_BASE_URL` | `http://127.0.0.1:5678` |
| `N8N_API_KEY` | API key public API (scope workflow/execution) |
| `N8N_FORWARD_URL` | `http://127.0.0.1:5678/webhook/omniclip-telegram` |
| `N8N_FORWARD_SECRET` | header `X-Omniclip-Secret` |
| `N8N_FORWARD_CHAT_IDS` | hanya chat ini yang boleh diteruskan |
