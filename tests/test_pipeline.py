from __future__ import annotations

from omniclip.clips import build_rules, split_rule_list
from omniclip.render import build_filter_complex, build_keep_segments_filter, remap_words_for_ranges, resolve_keep_ranges
from omniclip.videosource import VideoSourceError, extract_google_drive_id, normalize


def test_build_rules_defaults() -> None:
    rules = build_rules({})
    assert rules["clip_count"] == 3
    assert rules["min_duration"] == 15
    assert rules["max_duration"] == 60
    assert rules["aspect_ratio"] == "9:16"
    assert rules["subtitle_language"] == "id"


def test_build_rules_clamps() -> None:
    rules = build_rules({"clip_count": 99, "min_duration": 1, "max_duration": 2, "aspect_ratio": "4:3",
                         "subtitle_language": "fr"})
    assert rules["clip_count"] == 10
    assert rules["min_duration"] == 5
    assert rules["max_duration"] == 5
    assert rules["aspect_ratio"] == "9:16"
    assert rules["subtitle_language"] == "id"


def test_split_rule_list() -> None:
    assert split_rule_list("a, b\nc") == ["a", "b", "c"]
    assert split_rule_list(["x", "x", "y"]) == ["x", "y"]


def test_normalize_google_drive_file() -> None:
    url = "https://drive.google.com/file/d/1AbCdEfGhIjK/view?usp=sharing"
    assert extract_google_drive_id(url) == "1AbCdEfGhIjK"
    assert normalize(url) == (
        "https://drive.usercontent.google.com/download?id=1AbCdEfGhIjK&export=download&confirm=t"
    )


def test_normalize_rejects_drive_folder() -> None:
    try:
        normalize("https://drive.google.com/drive/folders/1AbCdEfGhIjK")
    except VideoSourceError as exc:
        assert "folder" in str(exc)
    else:
        raise AssertionError("folder link must raise")


def test_normalize_dropbox_adds_dl_1() -> None:
    assert normalize("https://www.dropbox.com/s/abc/clip.mp4?dl=0").endswith("dl=1")
    assert normalize("https://example.com/clip.mp4") == "https://example.com/clip.mp4"


def test_filter_complex_variants() -> None:
    podcast = build_filter_complex("podcast", None, "9:16")
    assert "boxblur" in podcast and podcast.endswith("[v]")
    gaming = build_filter_complex("gaming", None, "9:16")
    assert "vstack" in gaming
    square = build_filter_complex("podcast", None, "1:1")
    assert "crop=1080:1080" in square
    wide = build_filter_complex("podcast", None, "16:9")
    assert "crop=1920:1080" in wide


def test_keep_filter_and_ranges() -> None:
    ranges = [(0.5, 2.0), (3.0, 5.5)]
    built = build_keep_segments_filter(ranges)
    assert "concat=n=2:v=1:a=0[vout]" in built
    resolved = resolve_keep_ranges(
        [{"start": "00:00:10", "end": "00:00:12"}, {"start": "00:00:30", "end": "00:00:35"}], 5.0, 60.0
    )
    assert resolved == [(5.0, 7.0), (25.0, 30.0)]


def test_keep_ranges_collapses_full_coverage() -> None:
    assert resolve_keep_ranges([{"start": "00:00:00", "end": "00:01:00"}], 0.0, 60.0) == []


def test_remap_words_for_ranges() -> None:
    words = [
        {"text": "a", "start_ms": 6000, "end_ms": 6500},
        {"text": "b", "start_ms": 20000, "end_ms": 20500},
        {"text": "c", "start_ms": 10200, "end_ms": 10600},
    ]
    remapped = remap_words_for_ranges(words, [(1.0, 3.0), (5.0, 8.0)], 5.0)
    assert [w["text"] for w in remapped] == ["a", "c"]
    assert remapped[0]["start_ms"] == 0
    assert remapped[1]["start_ms"] == 2200
