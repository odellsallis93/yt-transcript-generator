import pytest

from transcripts.errors import NoTranscriptFound
from transcripts.models import CaptionTrack, TranslationLanguage, VideoCaptions

FR = TranslationLanguage(code="fr", name="French")

MANUAL_EN = CaptionTrack(
    base_url="https://yt/timedtext?lang=en",
    language_code="en",
    language_name="English",
    is_generated=False,
    translation_languages=(FR,),
)
ASR_EN = CaptionTrack(
    base_url="https://yt/timedtext?lang=en&kind=asr",
    language_code="en",
    language_name="English (auto)",
    is_generated=True,
)
ASR_DE = CaptionTrack(
    base_url="https://yt/timedtext?lang=de&kind=asr",
    language_code="de",
    language_name="German (auto)",
    is_generated=True,
)


def test_default_prefers_manual_track():
    captions = VideoCaptions("vid", (ASR_DE, MANUAL_EN))
    track, translate_to = captions.resolve(None)
    assert track is MANUAL_EN
    assert translate_to is None


def test_default_falls_back_to_first_generated():
    captions = VideoCaptions("vid", (ASR_DE, ASR_EN))
    track, _ = captions.resolve(None)
    assert track is ASR_DE


def test_explicit_language_prefers_manual_over_asr():
    captions = VideoCaptions("vid", (ASR_EN, MANUAL_EN))
    track, translate_to = captions.resolve("en")
    assert track is MANUAL_EN
    assert translate_to is None


def test_explicit_language_matches_generated():
    captions = VideoCaptions("vid", (MANUAL_EN, ASR_DE))
    track, _ = captions.resolve("de")
    assert track is ASR_DE


def test_translation_fallback():
    captions = VideoCaptions("vid", (MANUAL_EN, ASR_DE))
    track, translate_to = captions.resolve("fr")
    assert track is MANUAL_EN
    assert translate_to == "fr"


def test_unknown_language_raises_with_available_list():
    captions = VideoCaptions("vid", (MANUAL_EN, ASR_DE))
    with pytest.raises(NoTranscriptFound) as exc_info:
        captions.resolve("ja")
    assert exc_info.value.available == ["en", "de"]


def test_po_token_detection():
    track = CaptionTrack(
        base_url="https://yt/timedtext?lang=en&exp=xpe&pot=", 
        language_code="en",
        language_name="English",
        is_generated=False,
    )
    assert track.requires_po_token
    assert not MANUAL_EN.requires_po_token
