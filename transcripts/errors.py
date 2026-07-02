"""Exception taxonomy for transcript retrieval.

Every failure mode maps to one exception class carrying a human-readable
message and the HTTP status the web API should respond with. Callers only
need to catch the base class.
"""


class TranscriptError(Exception):
    """Base class for all transcript retrieval failures."""

    http_status = 502

    def __init__(self, video_id: str, message: str):
        self.video_id = video_id
        super().__init__(message)


class TranscriptsDisabled(TranscriptError):
    http_status = 404

    def __init__(self, video_id: str):
        super().__init__(video_id, "This video has no caption tracks, so no transcript is available.")


class NoTranscriptFound(TranscriptError):
    http_status = 404

    def __init__(self, video_id: str, requested: str, available: list[str]):
        self.requested = requested
        self.available = available
        super().__init__(
            video_id,
            f"No transcript available in '{requested}'. "
            f"Available languages: {', '.join(available) or 'none'}.",
        )


class VideoUnavailable(TranscriptError):
    http_status = 404

    def __init__(self, video_id: str):
        super().__init__(video_id, "This video is unavailable (private, deleted, or removed).")


class VideoUnplayable(TranscriptError):
    http_status = 404

    def __init__(self, video_id: str, reason: str | None, details: list[str]):
        parts = [reason or "Video is unplayable."]
        parts.extend(details)
        super().__init__(video_id, " ".join(parts))


class AgeRestricted(TranscriptError):
    http_status = 403

    def __init__(self, video_id: str):
        super().__init__(
            video_id,
            "This video is age-restricted and requires sign-in, so its transcript cannot be fetched.",
        )


class RequestBlocked(TranscriptError):
    http_status = 502

    def __init__(self, video_id: str):
        super().__init__(
            video_id,
            "YouTube blocked this request as suspected automation. This usually happens "
            "on cloud/data-center IPs; try a residential network, configure a rotating "
            "residential proxy (WEBSHARE_PROXY_USERNAME/WEBSHARE_PROXY_PASSWORD or "
            "YT_PROXY_URL), or set APIFY_API_TOKEN to enable the backup transcript "
            "service.",
        )


class IpBlocked(RequestBlocked):
    pass


class PoTokenRequired(TranscriptError):
    http_status = 502

    def __init__(self, video_id: str):
        super().__init__(
            video_id,
            "YouTube requires a proof-of-origin token for this caption track, "
            "which cannot be generated server-side.",
        )


class ConsentCookieFailed(TranscriptError):
    def __init__(self, video_id: str):
        super().__init__(video_id, "Could not get past YouTube's cookie consent page.")


class YouTubeDataUnparsable(TranscriptError):
    def __init__(self, video_id: str, what: str):
        super().__init__(
            video_id,
            f"Could not parse YouTube's response ({what}). "
            "YouTube may have changed their page format.",
        )


class BackupServiceFailed(TranscriptError):
    def __init__(self, video_id: str, detail: str):
        super().__init__(video_id, f"The backup transcript service failed: {detail}")


class YouTubeRequestFailed(TranscriptError):
    def __init__(self, video_id: str, status_code: int):
        self.status_code = status_code
        super().__init__(video_id, f"A request to YouTube failed with HTTP status {status_code}.")
