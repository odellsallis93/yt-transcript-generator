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
from transcripts.innertube import INNERTUBE_CLIENTS, PLAYER_URL, fetch_video_captions

VIDEO_ID = "abc12345678"

NUM_CLIENTS = len(INNERTUBE_CLIENTS)


def fetch(responses):
    session = FakeSession(responses)
    return fetch_video_captions(session, VIDEO_ID), session


def blocked(n):
    """n responses that read as bot-blocking (HTTP 429)."""
    return [FakeResponse("", status_code=429) for _ in range(n)]


def failed(n, status=500):
    return [FakeResponse("", status_code=status) for _ in range(n)]


def test_happy_path_uses_direct_player_call(fixtures):
    captions, session = fetch([FakeResponse(fixtures("player_ok.json"))])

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

    # No watch-page scrape and no API key: one keyless player call.
    assert len(session.requests) == 1
    method, url, body = session.requests[0]
    assert method == "POST"
    assert url == PLAYER_URL
    assert body["videoId"] == VIDEO_ID
    assert body["context"]["client"]["clientName"] == "ANDROID"


def test_blocked_client_falls_back_to_next_client(fixtures):
    captions, session = fetch(
        [FakeResponse(fixtures("player_bot.json")), FakeResponse(fixtures("player_ok.json"))]
    )
    assert len(captions.tracks) == 2

    clients = [body["context"]["client"]["clientName"] for _, _, body in session.requests]
    assert clients == ["ANDROID", "IOS"]


def test_each_client_sends_its_own_user_agent(fixtures):
    _, session = fetch(
        blocked(NUM_CLIENTS - 1) + [FakeResponse(fixtures("player_ok.json"))]
    )
    sent = [kwargs.get("headers", {}).get("User-Agent") for kwargs in session.kwargs]
    assert sent == [client["user_agent"] for client in INNERTUBE_CLIENTS]


def test_all_clients_blocked_falls_back_to_watch_page(fixtures):
    captions, session = fetch(
        blocked(NUM_CLIENTS)
        + [FakeResponse(fixtures("watch_page.html")), FakeResponse(fixtures("player_ok.json"))]
    )
    assert len(captions.tracks) == 2

    method, url, _ = session.requests[NUM_CLIENTS]
    assert method == "GET"
    assert "watch?v=" in url

    # The API key scraped from the page must be used for the player call.
    method, url, body = session.requests[NUM_CLIENTS + 1]
    assert method == "POST"
    assert "key=AIzaFixtureKey123_-abc" in url
    assert body["videoId"] == VIDEO_ID


def test_consent_wall_sets_cookie_and_retries(fixtures):
    captions, session = fetch(
        blocked(NUM_CLIENTS)
        + [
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
        fetch(failed(NUM_CLIENTS) + [FakeResponse(fixtures("consent_page.html"))] * 2)


def test_consent_failure_after_blocks_reports_the_block(fixtures):
    # When clients saw explicit bot-blocking, that diagnosis wins over a
    # secondary watch-page failure: it is what drives retries and the backup.
    with pytest.raises(RequestBlocked):
        fetch(blocked(NUM_CLIENTS) + [FakeResponse(fixtures("consent_page.html"))] * 2)


def test_captcha_page_raises_ip_blocked(fixtures):
    with pytest.raises(IpBlocked):
        fetch(blocked(NUM_CLIENTS) + [FakeResponse(fixtures("captcha_page.html"))])


def test_unparsable_watch_page():
    with pytest.raises(YouTubeDataUnparsable):
        fetch(failed(NUM_CLIENTS) + [FakeResponse("<html>no key here</html>")])


def test_http_429_everywhere_raises_ip_blocked():
    with pytest.raises(IpBlocked):
        fetch(blocked(NUM_CLIENTS + 1))


def test_http_500_everywhere_raises_request_failed():
    with pytest.raises(YouTubeRequestFailed) as exc_info:
        fetch(failed(NUM_CLIENTS + 1))
    assert exc_info.value.status_code == 500


def test_bot_playability_on_all_paths_raises_request_blocked(fixtures):
    responses = [FakeResponse(fixtures("player_bot.json"))] * NUM_CLIENTS + [
        FakeResponse(fixtures("watch_page.html")),
        FakeResponse(fixtures("player_bot.json")),
    ]
    with pytest.raises(RequestBlocked):
        fetch(responses)


@pytest.mark.parametrize(
    ("fixture_name", "expected_error"),
    [
        ("player_age_restricted.json", AgeRestricted),
        ("player_unavailable.json", VideoUnavailable),
        ("player_unplayable.json", VideoUnplayable),
        ("player_no_captions.json", TranscriptsDisabled),
    ],
)
def test_definitive_player_answers_do_not_try_other_clients(
    fixtures, fixture_name, expected_error
):
    session = FakeSession([FakeResponse(fixtures(fixture_name))])
    with pytest.raises(expected_error):
        fetch_video_captions(session, VIDEO_ID)
    assert len(session.requests) == 1


def test_unplayable_includes_subreason(fixtures):
    with pytest.raises(VideoUnplayable) as exc_info:
        fetch([FakeResponse(fixtures("player_unplayable.json"))])
    assert "not made this video available in your country" in str(exc_info.value)
