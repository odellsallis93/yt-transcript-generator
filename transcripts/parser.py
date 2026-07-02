"""Parsing of YouTube timedtext XML into transcript segments.

The timedtext endpoint returns documents like:

    <transcript>
        <text start="12.3" dur="4.1">Hello &amp;amp; welcome</text>
        ...
    </transcript>

Notes on the quirks handled here:
- Entities are double-escaped: the XML parser decodes one level, and the
  remaining HTML entities (e.g. ``&#39;``) need ``html.unescape``.
- Text may contain inline markup (``<i>``, ``<b>``, styling spans) which we
  strip for a plain-text transcript.
- The ``dur`` attribute is occasionally missing (typically the last cue).
"""

import re
from html import unescape

from defusedxml import ElementTree

from .errors import YouTubeDataUnparsable
from .models import TranscriptSegment

_TAG_RE = re.compile(r"<[^>]+>")


def parse_timedtext(xml_text: str, video_id: str) -> list[TranscriptSegment]:
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        raise YouTubeDataUnparsable(video_id, "timedtext response is not valid XML")

    segments = []
    for element in root.iter("text"):
        if element.text is None:
            continue
        text = _TAG_RE.sub("", unescape(element.text)).strip()
        if not text:
            continue
        try:
            start = float(element.attrib["start"])
        except (KeyError, ValueError):
            continue
        duration = float(element.attrib.get("dur", 0.0))
        segments.append(TranscriptSegment(text=text, start=start, duration=duration))
    return segments
