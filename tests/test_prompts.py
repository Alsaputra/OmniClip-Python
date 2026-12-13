from __future__ import annotations

from omniclip import prompts


def test_chunk_transcript_keeps_lines_intact() -> None:
    lines = [f"line-{index:03d} " + "x" * 80 for index in range(60)]
    text = "\n".join(lines)
    chunks = prompts.chunk_transcript(text, 500)
    assert len(chunks) > 1
    assert all(len(chunk) <= 500 for chunk in chunks)
    assert "\n".join(chunks) == text
    assert prompts.chunk_transcript("short", 500) == ["short"]


def test_parse_ai_response_variants() -> None:
    assert prompts.parse_ai_response('[{"judul": "a"}]') == [{"judul": "a"}]
    assert prompts.parse_ai_response('```json\n[{"judul": "b"}]\n```') == [{"judul": "b"}]
    assert prompts.parse_ai_response('<think>hmm</think>[{"judul": "c"}]') == [{"judul": "c"}]
    assert prompts.parse_ai_response('{"segments": [{"judul": "d"}]}') == [{"judul": "d"}]
    assert prompts.parse_ai_response("bukan json") == []


def test_system_prompt_per_content_type() -> None:
    assert "Gaming Content Specialist" in prompts.build_system_prompt("gaming")
    assert "Creative Vlog Director" in prompts.build_system_prompt("vlog")
    assert "Creative Director, Viral Video Editor" in prompts.build_system_prompt("trending")
    assert "Art Director" in prompts.build_system_prompt("podcast")
    assert "Temukan 3 momen" in prompts.build_system_prompt("podcast")


def test_campaign_brief_is_appended() -> None:
    rules = {
        "clip_count": 2,
        "min_duration": 20,
        "max_duration": 40,
        "aspect_ratio": "1:1",
        "banned_words": ["judi"],
        "required_elements": ["logo"],
    }
    prompt = prompts.build_system_prompt("podcast", rules, "Brief resmi.")
    assert "Temukan 2 momen" in prompt
    assert "ARAHAN KAMPANYE PENYELENGGARA" in prompt
    assert "- Durasi setiap klip: 20-40 detik." in prompt
    assert "judi" in prompt and "logo" in prompt
    # No brief, no campaign block.
    assert "ARAHAN KAMPANYE" not in prompts.build_system_prompt("podcast", rules, None)


def test_time_helpers() -> None:
    assert prompts.time_to_seconds("01:02:03") == 3723
    assert prompts.time_to_seconds("02:30") == 150
    assert prompts.seconds_to_time(3723) == "01:02:03"
    assert prompts.format_milliseconds_to_time(3_723_400) == "01:02:03"


def test_sanitize_timestamp_against_max() -> None:
    assert prompts.sanitize_timestamp_against_max("02:22:00", 3_600_000) == "00:22:00"
    assert prompts.sanitize_timestamp_against_max("00:22:00", 3_600_000) == "00:22:00"
    assert prompts.sanitize_timestamp_against_max("02:22:00", 600_000) == "02:22:00"


def test_sanitize_keep_segments() -> None:
    segments = [
        {"start": "00:00:30", "end": "00:00:40"},
        {"start": "00:00:10", "end": "00:00:20"},
        {"start": "00:00:15", "end": "00:00:35"},
        {"start": "00:00:50", "end": "00:00:45"},
        {"end": "00:00:50"},
        "bukan dict",
    ]
    assert prompts.sanitize_keep_segments(segments) == [
        {"start": "00:00:10", "end": "00:00:20"},
        {"start": "00:00:30", "end": "00:00:40"},
    ]


def test_segment_violates_banned_words_ignores_meta_fields() -> None:
    segment = {"judul_ide": "Cerita biasa", "analisis_hook": {"stakes": "tidak ada unsur judi"}}
    assert prompts.segment_violates_banned_words(segment, ["judi"]) is False
    assert prompts.segment_violates_banned_words({"caption_post": "Main JUDI online"}, ["judi"]) is True
    assert prompts.segment_violates_banned_words({"hashtags": ["judi"]}, ["judi"]) is True


def test_apply_campaign_duration_clamps() -> None:
    start, end = prompts.apply_campaign_duration("00:00:10", "00:00:90", None, [], 15, 60)
    assert (start, end) == ("00:00:10", "00:01:10")
    start, end = prompts.apply_campaign_duration("00:00:10", "00:00:12", None, [], 15, 60)
    assert (start, end) == ("00:00:10", "00:00:25")
    start, end = prompts.apply_campaign_duration("00:05:00", "00:05:30", 120_000, [], 15, 60)
    assert start == "00:01:45" and end == "00:02:00"


def test_apply_campaign_duration_uses_words() -> None:
    words = [
        {"start_ms": 10_000, "end_ms": 11_000},
        {"start_ms": 12_000, "end_ms": 31_000},
        {"start_ms": 33_000, "end_ms": 40_000},
        {"start_ms": 41_000, "end_ms": 50_000},
    ]
    start, end = prompts.apply_campaign_duration("00:00:10", "00:00:55", None, words, 15, 35)
    assert (start, end) == ("00:00:10", "00:00:40")


def test_constrain_keep_segments_to_window() -> None:
    segments = [{"start": "00:00:05", "end": "00:00:20"}]
    assert prompts.constrain_keep_segments_to_window(segments, "00:00:10", "00:00:15", 3) == [
        {"start": "00:00:10", "end": "00:00:15"}
    ]
    assert prompts.constrain_keep_segments_to_window(segments, "00:00:10", "00:01:00", 20) == [
        {"start": "00:00:10", "end": "00:01:00"}
    ]


def test_ranges_overlap() -> None:
    ranges = [{"start": 10, "end": 20}]
    assert prompts.ranges_overlap(ranges, 15, 25) is True
    assert prompts.ranges_overlap(ranges, 20, 25) is False


def test_extract_video_id() -> None:
    assert prompts.extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert prompts.extract_video_id("https://youtu.be/dQw4w9WgXcQ?t=5") == "dQw4w9WgXcQ"
    assert prompts.extract_video_id("https://example.com/clip.mp4") is None
