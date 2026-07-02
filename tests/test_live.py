"""Optional live smoke test against real YouTube.

Skipped by default: data-center IPs (CI, cloud VMs) are blocked by YouTube.
Run from a residential network with:

    LIVE_YT_TESTS=1 python -m pytest tests/test_live.py -v
"""

import os

import pytest

import transcripts

pytestmark = pytest.mark.skipif(
    os.environ.get("LIVE_YT_TESTS") != "1",
    reason="live YouTube tests disabled (set LIVE_YT_TESTS=1)",
)

# "Me at the zoo" — the first YouTube video, with stable captions.
VIDEO_ID = "jNQXAC9IVRw"


def test_live_fetch():
    captions = transcripts.get_captions(VIDEO_ID)
    assert captions.tracks

    track, translate_to = captions.resolve(None)
    segments = transcripts.fetch_segments(track, VIDEO_ID, translate_to)

    assert segments
    assert all(s.text for s in segments)
    assert all(s.start >= 0 for s in segments)
