"""HTTP layer: session construction and response checking.

All YouTube traffic goes through ``checked_get``/``checked_post`` so that
block detection (HTTP 429) and generic failures are handled in one place.
"""

import random

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .errors import IpBlocked, YouTubeRequestFailed
from .proxies import from_env as proxy_from_env

# Browser-like identities for watch-page/timedtext requests. A pool (rather
# than one pinned string) so that rebuilding a session after a block also
# rotates the fingerprint. InnerTube player calls override this per-request
# with the UA matching the client identity they claim.
_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Safari/605.1.15",
)


def build_session() -> requests.Session:
    """Create a session with retries for transient server errors.

    429 is deliberately excluded from retries: hammering a rate limit makes
    blocks worse. Proxy env vars (HTTPS_PROXY/HTTP_PROXY) are honored by
    requests automatically, giving users on blocked IPs an escape hatch;
    first-class proxy config (Webshare / YT_PROXY_*, see transcripts.proxies)
    takes precedence over those.

    Accept-Language is pinned so YouTube's reason strings and language names
    stay in English, which our playability checks depend on.
    """
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": random.choice(_USER_AGENTS),
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    proxy = proxy_from_env()
    if proxy is not None:
        session.proxies.update(proxy.to_requests_dict())
        if proxy.rotating:
            # A kept-alive TCP connection pins the proxy exit IP, which
            # defeats per-connection rotation.
            session.headers["Connection"] = "close"
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _check(response: requests.Response, video_id: str) -> requests.Response:
    if response.status_code == 429:
        raise IpBlocked(video_id)
    if not 200 <= response.status_code < 300:
        raise YouTubeRequestFailed(video_id, response.status_code)
    return response


def checked_get(session: requests.Session, url: str, video_id: str) -> requests.Response:
    return _check(session.get(url, timeout=15), video_id)


def checked_post(
    session: requests.Session,
    url: str,
    json_body: dict,
    video_id: str,
    headers: dict | None = None,
) -> requests.Response:
    return _check(session.post(url, json=json_body, timeout=15, headers=headers), video_id)
