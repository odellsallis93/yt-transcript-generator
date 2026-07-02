"""Immutable data model for caption metadata and transcript segments.

These types are pure data: they hold no HTTP session and perform no I/O,
which keeps track selection trivially testable.
"""

from dataclasses import dataclass, field

from .errors import NoTranscriptFound


@dataclass(frozen=True)
class TranslationLanguage:
    code: str
    name: str


@dataclass(frozen=True)
class CaptionTrack:
    """One caption track as advertised by the player metadata."""

    base_url: str
    language_code: str
    language_name: str
    is_generated: bool
    translation_languages: tuple[TranslationLanguage, ...] = ()

    @property
    def requires_po_token(self) -> bool:
        # Tracks in YouTube's proof-of-origin experiment carry this marker in
        # their signed URL; fetching them without an attestation token fails.
        return "&exp=xpe" in self.base_url


@dataclass(frozen=True)
class TranscriptSegment:
    text: str
    start: float
    duration: float


@dataclass(frozen=True)
class VideoCaptions:
    """All caption tracks available for one video."""

    video_id: str
    tracks: tuple[CaptionTrack, ...] = field(default=())

    def resolve(self, language: str | None) -> tuple[CaptionTrack, str | None]:
        """Pick the track to fetch for a requested language.

        Returns ``(track, translate_to)`` where ``translate_to`` is a language
        code to machine-translate into, or ``None`` for a native fetch.

        Selection rules:
        - No language requested: prefer a manually created track, otherwise the
          first track YouTube listed.
        - Language requested: prefer a native track in that language (manual
          over auto-generated), then fall back to machine translation via any
          translatable track.
        """
        manual = [t for t in self.tracks if not t.is_generated]
        generated = [t for t in self.tracks if t.is_generated]

        if language is None:
            chosen = (manual or list(self.tracks))[0]
            return chosen, None

        for pool in (manual, generated):
            for track in pool:
                if track.language_code == language:
                    return track, None

        for track in manual + generated:
            if any(tl.code == language for tl in track.translation_languages):
                return track, language

        raise NoTranscriptFound(
            self.video_id, language, [t.language_code for t in self.tracks]
        )
