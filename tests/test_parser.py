import pytest

from transcripts.errors import YouTubeDataUnparsable
from transcripts.parser import parse_timedtext


def test_parses_segments(fixtures):
    segments = parse_timedtext(fixtures("timedtext.xml"), "abc12345678")

    # The empty cue is dropped; four real cues remain.
    assert len(segments) == 4

    assert segments[0].text == "Hello & welcome"
    assert segments[0].start == 0.0
    assert segments[0].duration == 2.5

    # Inline tags stripped, double-escaped entities decoded.
    assert segments[1].text == "emphasized text with 'quotes'"

    # Newlines inside a cue are preserved as-is.
    assert segments[2].text == "multi\nline cue"

    # Missing dur defaults to 0.
    assert segments[3].text == "last cue without dur"
    assert segments[3].duration == 0.0


def test_invalid_xml_raises():
    with pytest.raises(YouTubeDataUnparsable):
        parse_timedtext("this is not xml <", "abc12345678")


def test_empty_transcript_document():
    assert parse_timedtext("<transcript></transcript>", "abc12345678") == []
