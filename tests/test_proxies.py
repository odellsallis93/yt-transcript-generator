"""Unit tests for proxy configuration (env parsing, Webshare URL building)."""

import pytest

import transcripts
from transcripts import proxies
from transcripts.client import build_session

PROXY_ENV_VARS = (
    "WEBSHARE_PROXY_USERNAME",
    "WEBSHARE_PROXY_PASSWORD",
    "WEBSHARE_PROXY_LOCATIONS",
    "WEBSHARE_PROXY_DOMAIN",
    "WEBSHARE_PROXY_PORT",
    "YT_PROXY_URL",
    "YT_PROXY_HTTP_URL",
    "YT_PROXY_HTTPS_URL",
    "YT_PROXY_ROTATING",
    "YT_BLOCK_RETRIES",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in PROXY_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_no_env_means_no_proxy():
    assert proxies.from_env() is None


def test_webshare_env_builds_rotating_url(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")

    config = proxies.from_env()
    assert config is not None
    assert config.rotating is True
    assert config.default_block_retries == 10
    assert config.http_url == "http://myuser-rotate:secret@p.webshare.io:80/"
    assert config.https_url == config.http_url


def test_webshare_rotate_suffix_not_duplicated(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser-rotate")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    config = proxies.from_env()
    assert config.http_url == "http://myuser-rotate:secret@p.webshare.io:80/"


def test_webshare_location_filter(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    monkeypatch.setenv("WEBSHARE_PROXY_LOCATIONS", "us, de")
    config = proxies.from_env()
    assert config.http_url == "http://myuser-US-DE-rotate:secret@p.webshare.io:80/"


def test_generic_single_url_covers_both_schemes(monkeypatch):
    monkeypatch.setenv("YT_PROXY_URL", "http://user:pass@proxy.example:3128")
    config = proxies.from_env()
    assert config.rotating is False
    assert config.default_block_retries == 1
    assert config.to_requests_dict() == {
        "http": "http://user:pass@proxy.example:3128",
        "https": "http://user:pass@proxy.example:3128",
    }


def test_generic_per_scheme_urls(monkeypatch):
    monkeypatch.setenv("YT_PROXY_HTTP_URL", "http://proxy.example:3128")
    monkeypatch.setenv("YT_PROXY_HTTPS_URL", "http://proxy.example:3129")
    config = proxies.from_env()
    assert config.to_requests_dict() == {
        "http": "http://proxy.example:3128",
        "https": "http://proxy.example:3129",
    }


def test_generic_rotating_flag(monkeypatch):
    monkeypatch.setenv("YT_PROXY_URL", "http://rotating.example:3128")
    monkeypatch.setenv("YT_PROXY_ROTATING", "1")
    config = proxies.from_env()
    assert config.rotating is True
    assert config.default_block_retries == 10


def test_webshare_takes_precedence_over_generic(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    monkeypatch.setenv("YT_PROXY_URL", "http://other.example:3128")
    config = proxies.from_env()
    assert "p.webshare.io" in config.http_url


def test_build_session_applies_proxy_and_disables_keepalive(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    session = build_session()
    assert session.proxies["https"] == "http://myuser-rotate:secret@p.webshare.io:80/"
    assert session.headers["Connection"] == "close"


def test_build_session_without_proxy_keeps_connections_alive():
    session = build_session()
    assert not session.proxies
    # requests' default; must not be overridden to "close" without a rotating proxy.
    assert session.headers["Connection"] == "keep-alive"


def test_block_retries_default_without_proxy():
    assert transcripts._block_retries() == 1


def test_block_retries_default_with_rotating_proxy(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    assert transcripts._block_retries() == 10


def test_block_retries_env_override_wins(monkeypatch):
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "myuser")
    monkeypatch.setenv("WEBSHARE_PROXY_PASSWORD", "secret")
    monkeypatch.setenv("YT_BLOCK_RETRIES", "3")
    assert transcripts._block_retries() == 3
