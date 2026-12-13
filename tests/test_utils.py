from __future__ import annotations

from omniclip.utils import (
    extract_clean_words,
    milliseconds_to_ass_time,
    milliseconds_to_time_format,
    parse_time_to_milliseconds,
)


def test_parse_clock_times() -> None:
    assert parse_time_to_milliseconds("00:00:10") == 10_000
    assert parse_time_to_milliseconds("01:02:03.450") == 3_723_450
    assert parse_time_to_milliseconds("02:03,5") == 123_500
    assert parse_time_to_milliseconds("12.5") == 12_500
    assert parse_time_to_milliseconds(3) == 3_000
    assert parse_time_to_milliseconds("not a time") == 0


def test_format_roundtrip() -> None:
    assert milliseconds_to_time_format(3_723_450) == "01:02:03.450"
    assert milliseconds_to_time_format(-50) == "00:00:00.000"
    assert milliseconds_to_ass_time(3_723_456) == "1:02:03.45"


def test_clean_words_drops_punctuation() -> None:
    assert extract_clean_words("Halo, dunia! Ini (tes).") == ["halo", "dunia", "ini", "tes"]
