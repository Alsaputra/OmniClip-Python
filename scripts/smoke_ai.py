"""Probe the real AI chain end to end: prompt -> provider fallback -> parsed segments."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip import prompts  # noqa: E402
from omniclip.providers import ProviderError, build_chain, call_with_fallback  # noqa: E402

TRANSCRIPT = """00:00:05 Pembicara: Jadi gini, banyak orang mengira bahwa belajar bisnis itu harus punya modal besar dulu.
00:00:12 Pembicara: Padahal ada satu hal yang jauh lebih penting, dan hampir semua orang melewatkannya.
00:00:20 Pembicara: Saya pernah mulai usaha dengan modal dua ratus ribu rupiah saja waktu kuliah.
00:00:28 Pembicara: Yang bikin saya bertahan bukan uang, tapi kebiasaan mencatat setiap pengeluaran harian.
00:00:36 Pembicara: Kalau kamu mau mulai, jangan tunggu modal, mulai dari catatan sekecil apa pun hari ini.
00:00:44 Pembicara: Oke, itu dulu ceritanya, nanti kita lanjut soal cara menaikkan harga jual."""

chain = build_chain()
print("chain:", [provider.label for provider in chain])
if not chain:
    raise SystemExit("no providers configured")

system_prompt = prompts.build_system_prompt("podcast")
active = 0
for attempt in range(len(chain)):
    try:
        raw, label, active = call_with_fallback(chain, system_prompt, prompts.build_user_prompt(TRANSCRIPT), active)
        break
    except ProviderError as exc:
        print(f"all providers failed: {exc}")
        raise SystemExit(1)

print("used provider:", label)
print("raw length:", len(raw))
segments = prompts.parse_ai_response(raw)
print("segments parsed:", len(segments))
if not segments:
    print("RAW:", raw[:500])
    raise SystemExit(1)

for segment in segments:
    keys = sorted(segment.keys())
    print("keys:", ", ".join(keys[:14]))
    print(
        json.dumps(
            {
                "judul_ide": segment.get("judul_ide"),
                "skor_hook": segment.get("skor_hook"),
                "start_phrase": segment.get("start_phrase"),
                "end_phrase": segment.get("end_phrase"),
                "keep_segments": segment.get("keep_segments"),
            },
            ensure_ascii=False,
        )[:400]
    )
    assert segment.get("judul_ide"), "judul_ide missing"
    assert segment.get("start_phrase"), "start_phrase missing"
    assert segment.get("keep_segments"), "keep_segments missing"

print("PASS: provider chain returned parseable clip segments")
