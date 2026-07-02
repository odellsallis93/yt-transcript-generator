import pytest

from tests.conftest import FakeResponse, FakeSession
from transcripts.errors import (
    AgeRestricted,
    ConsentCookieFailed,
    IpBlocked,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeDataUnparsable,
    YouTubeRequestFailed,
)
from transcripts.innertube import fetch_video_captions

VIDEO_ID = "abc12345678"


def fetch(responses):
    session = FakeSession(responses)
    return fetch_video_captions(session, VIDEO_ID), session


def test_happy_path_builds_tracks(fixtures):
    captions, session = fetch(
        [FakeResponse(fixtures("watch_page.html")), FakeResponse(fixtures("player_ok.json"))]
    )

    assert captions.video_id == VIDEO_ID
    assert len(captions.tracks) == 2

    en, de = captions.tracks
    assert en.language_code == "en"
    assert en.language_name == "English"
    assert not en.is_generated
    assert "&fmt=srv3" not in en.base_url, "srv3 format param must be stripped"
    assert {tl.code for tl in en.translation_languages} == {"fr", "es"}

    assert de.language_code == "de"
    assert de.language_name == "German (auto-generated)"
    assert de.is_generated
    assert de.translation_languages == ()

    # The API key scraped from the page must be used for the player call.
    method, url, body = session.requests[1]
    assert method == "POST"
    assert "key=AIzaFixtureKey123_-abc" in url
    assert body["videoId"] == VIDEO_ID
    assert body["context"]["client"]["clientName"] == "ANDROID"


def test_consent_wall_sets_cookie_and_retries(fixtures):
    captions, session = fetch(
        [
            FakeResponse(fixtures("consent_page.html")),
            FakeResponse(fixtures("watch_page.html")),
            FakeResponse(fixtures("player_ok.json")),
        ]
    )
    assert len(captions.tracks) == 2
    name, value, kwargs = session.cookies.set_calls[0]
    assert name == "CONSENT"
    assert value == "YES+cb.20260101-01-p0.en+FX+123"
    assert kwargs["domain"] == ".youtube.com"


def test_persistent_consent_wall_fails(fixtures):
    with pytest.raises(ConsentCookieFailed):
        fetch([FakeResponse(fixtures("consent_page.html"))] * 2)


def test_captcha_page_raises_ip_blocked(fixtures):
    with pytest.raises(IpBlocked):
        fetch([FakeResponse(fixtures("captcha_page.html"))])


def test_unparsable_watch_page():
    with pytest.raises(YouTubeDataUnparsable):
        fetch([FakeResponse("<html>no key here</html>")])


def test_http_429_raises_ip_blocked():
    with pytest.raises(IpBlocked):
        fetch([FakeResponse("", status_code=429)])


def test_http_500_raises_request_failed():
    with pytest.raises(YouTubeRequestFailed) as exc_info:
        fetch([FakeResponse("", status_code=500)])
    assert exc_info.value.status_code == 500


@pytest.mark.parametrize(
    ("fixture_name", "expected_error"),
    [
        ("player_bot.json", RequestBlocked),
        ("player_age_restricted.json", AgeRestricted),
        ("player_unavailable.json", VideoUnavailable),
        ("player_unplayable.json", VideoUnplayable),
        ("player_no_captions.json", TranscriptsDisabled),
    ],
)
def test_player_failure_modes(fixtures, fixture_name, expected_error):
    with pytest.raises(expected_error):
        fetch([FakeResponse(fixtures("watch_page.html")), FakeResponse(fixtures(fixture_name))])


def test_unplayable_includes_subreason(fixtures):
    with pytest.raises(VideoUnplayable) as exc_info:
        fetch(
            [
                FakeResponse(fixtures("watch_page.html")),
                FakeResponse(fixtures("player_unplayable.json")),
            ]
        )
    assert "not made this video available in your country" in str(exc_info.value)
