from __future__ import annotations

from omniclip.subtitles import (
    build_ass_content,
    extract_words_from_transcript,
    group_words_into_dialogue_lines,
    milliseconds_to_ass_time,
    parse_json3_words,
    snap_boundaries,
)


def _words(count: int, step_ms: int = 500) -> list[dict]:
    return [{"text": f"kata{i}", "start_ms": i * step_ms, "end_ms": i * step_ms + 400} for i in range(count)]


def test_parse_json3_words() -> None:
    payload = {
        "events": [
            {"tStartMs": 1000, "segs": [{"utf8": "halo", "tOffsetMs": 0}, {"utf8": "dunia", "tOffsetMs": 200}]},
            {"tStartMs": 3000, "segs": [{"utf8": "\n"}]},
        ]
    }
    words = parse_json3_words(payload)
    assert [w["text"] for w in words] == ["halo", "dunia"]
    assert words[0]["start_ms"] == 1000
    assert words[1]["start_ms"] == 1200


def test_extract_words_from_vtt() -> None:
    vtt = (
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nhalo dunia\n\n"
        "00:00:04.000 --> 00:00:06.000\nini tes\n"
    )
    words = extract_words_from_transcript(vtt)
    assert [w["text"] for w in words] == ["halo", "dunia", "ini", "tes"]
    assert words[0]["start_ms"] == 1000


def test_snap_boundaries_snaps_to_nearest_words() -> None:
    words = _words(120, step_ms=500)
    snapped = snap_boundaries("00:00:10", "00:00:20", None, None, words)
    assert snapped["start_seconds"] <= 10.0
    assert snapped["end_seconds"] >= 20.0
    assert snapped["duration_seconds"] > 0
    assert snapped["start_time"].count(":") == 2


def test_snap_boundaries_handles_empty_transcript() -> None:
    snapped = snap_boundaries("00:00:10", "00:00:40")
    assert snapped["start_seconds"] == 9.7
    assert snapped["duration_seconds"] == 30.65


def test_snap_boundaries_repairs_hour_hallucination() -> None:
    words = _words(200, step_ms=500)
    snapped = snap_boundaries("02:00:05", "02:00:20", None, None, words)
    assert snapped["start_seconds"] < 100


def test_group_words_and_ass_output(tmp_path) -> None:
    words = _words(9)
    lines = group_words_into_dialogue_lines(words)
    assert 3 <= len(lines) <= 9
    ass = build_ass_content(lines, "DejaVu Sans", "Judul Klip", 5.0)
    assert "[Script Info]" in ass
    assert "Dialogue: 1," in ass
    assert ass.count("Dialogue: 0,") == len(lines)
    assert "KATA0" in ass
