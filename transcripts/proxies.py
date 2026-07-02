"""First-class proxy support for YouTube requests.

Modeled on youtube-transcript-api's proxy configs: a generic HTTP/HTTPS proxy,
plus a zero-boilerplate setup for Webshare rotating residential proxies — the
most reliable way to work around YouTube's blocking of cloud/data-center IPs.

Configuration (environment variables):

- ``WEBSHARE_PROXY_USERNAME`` / ``WEBSHARE_PROXY_PASSWORD`` — enables Webshare
  rotating residential proxies (the "Proxy Username"/"Proxy Password" from
  https://dashboard.webshare.io/proxy/settings; requires a "Residential"
  package, not "Proxy Server" or "Static Residential").
- ``WEBSHARE_PROXY_LOCATIONS`` — optional comma-separated country codes (e.g.
  ``us,de``) to limit the IP pool to specific locations.
- ``YT_PROXY_URL`` — any generic proxy URL, used for both HTTP and HTTPS
  (e.g. ``http://user:pass@my-proxy.example:3128``).
- ``YT_PROXY_HTTP_URL`` / ``YT_PROXY_HTTPS_URL`` — per-scheme overrides.
- ``YT_PROXY_ROTATING`` — set to ``1`` if the generic proxy rotates its exit
  IP per connection; enables keep-alive prevention and raises the default
  block-retry count so each retry gets a fresh IP.

Rotating configs disable HTTP keep-alive (a kept-alive TCP connection pins
the exit IP, defeating rotation) and default to 10 blocked-request retries
(``YT_BLOCK_RETRIES`` still takes precedence).

The plain ``HTTPS_PROXY``/``HTTP_PROXY`` env vars keep working as before via
the requests library itself; the settings here take precedence over them.
"""

import os
from dataclasses import dataclass

WEBSHARE_DEFAULT_DOMAIN = "p.webshare.io"
WEBSHARE_DEFAULT_PORT = "80"

_ROTATING_DEFAULT_RETRIES = 10
_STATIC_DEFAULT_RETRIES = 1


@dataclass(frozen=True)
class ProxyConfig:
    http_url: str
    https_url: str
    # Rotating proxies exit from a different IP per connection; this drives
    # keep-alive prevention and the default number of blocked-request retries.
    rotating: bool = False

    @property
    def default_block_retries(self) -> int:
        return _ROTATING_DEFAULT_RETRIES if self.rotating else _STATIC_DEFAULT_RETRIES

    def to_requests_dict(self) -> dict[str, str]:
        return {"http": self.http_url, "https": self.https_url}


def from_env() -> ProxyConfig | None:
    """Build the proxy config from environment variables, or None."""
    username = os.environ.get("WEBSHARE_PROXY_USERNAME")
    password = os.environ.get("WEBSHARE_PROXY_PASSWORD")
    if username and password:
        url = _webshare_url(username, password)
        return ProxyConfig(http_url=url, https_url=url, rotating=True)

    generic = os.environ.get("YT_PROXY_URL")
    http_url = os.environ.get("YT_PROXY_HTTP_URL") or generic
    https_url = os.environ.get("YT_PROXY_HTTPS_URL") or generic
    if not http_url and not https_url:
        return None
    rotating = os.environ.get("YT_PROXY_ROTATING", "").lower() in ("1", "true", "yes")
    return ProxyConfig(
        http_url=http_url or https_url,
        https_url=https_url or http_url,
        rotating=rotating,
    )


def _webshare_url(username: str, password: str) -> str:
    """Webshare rotating-residential endpoint URL.

    Format (matches youtube-transcript-api's WebshareProxyConfig):
    ``http://<username>[-<CC>...]-rotate:<password>@p.webshare.io:80/``
    """
    suffix = "-rotate"
    if username.endswith(suffix):
        username = username[: -len(suffix)]

    locations = os.environ.get("WEBSHARE_PROXY_LOCATIONS", "")
    location_codes = "".join(
        f"-{code.strip().upper()}" for code in locations.split(",") if code.strip()
    )

    domain = os.environ.get("WEBSHARE_PROXY_DOMAIN", WEBSHARE_DEFAULT_DOMAIN)
    port = os.environ.get("WEBSHARE_PROXY_PORT", WEBSHARE_DEFAULT_PORT)
    return f"http://{username}{location_codes}{suffix}:{password}@{domain}:{port}/"
