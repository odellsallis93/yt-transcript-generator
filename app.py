"""YouTube Transcript Exporter — Flask backend.

Serves the single-page frontend and exposes a small JSON API that fetches
time-coded transcripts for a given YouTube video URL, using the in-repo
`transcripts` package (see PLAN.md for its design).
"""

import re

from flask import Flask, jsonify, request, send_from_directory

from transcripts import RequestBlocked, TranscriptError, fetch_segments, get_captions
from transcripts import apify

app = Flask(__name__, static_folder="static")

VIDEO_ID_PATTERNS = [
    r"(?:youtube\.com/watch\?(?:.*&)?v=)([\w-]{11})",
    r"(?:youtu\.be/)([\w-]{11})",
    r"(?:youtube\.com/embed/)([\w-]{11})",
    r"(?:youtube\.com/shorts/)([\w-]{11})",
    r"(?:youtube\.com/live/)([\w-]{11})",
    r"^([\w-]{11})$",  # bare video ID
]


def extract_video_id(url: str) -> str | None:
    url = url.strip()
    for pattern in VIDEO_ID_PATTERNS:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


def _backup_transcript_response(video_id: str, original: TranscriptError):
    """Respond via the Apify fallback, or with the original block error."""
    if not apify.is_configured():
        return jsonify({"error": str(original)}), original.http_status

    try:
        segments = apify.fetch_transcript(video_id)
    except TranscriptError as backup_exc:
        return jsonify({"error": f"{original} {backup_exc}"}), original.http_status

    # The backup actor returns the video's default track and reports no
    # language metadata, so the response advertises a single opaque track.
    language_info = {"code": "", "name": "Default track (backup service)"}
    return jsonify(
        {
            "videoId": video_id,
            "language": language_info,
            "isGenerated": False,
            "isTranslated": False,
            "availableLanguages": [
                {"code": "", "name": language_info["name"], "generated": False}
            ],
            "translationLanguages": [],
            "segments": [
                {"start": s.start, "duration": s.duration, "text": s.text} for s in segments
            ],
            "source": "apify",
        }
    )


@app.route("/api/transcript")
def get_transcript():
    url = request.args.get("url", "")
    language = request.args.get("lang")  # optional explicit language code

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Could not find a valid YouTube video ID in that link."}), 400

    try:
        captions = get_captions(video_id)
        track, translate_to = captions.resolve(language)
        segments = fetch_segments(track, video_id, translate_to=translate_to)
    except RequestBlocked as exc:
        # YouTube refused to talk to us at all; hand the video off to the
        # backup transcript service if one is configured.
        return _backup_transcript_response(video_id, exc)
    except TranscriptError as exc:
        return jsonify({"error": str(exc)}), exc.http_status

    if translate_to:
        translation = next(
            tl for tl in track.translation_languages if tl.code == translate_to
        )
        language_info = {"code": translation.code, "name": f"{translation.name} (translated)"}
    else:
        language_info = {"code": track.language_code, "name": track.language_name}

    # Translation targets, deduplicated and excluding languages that already
    # exist as native caption tracks.
    native_codes = {t.language_code for t in captions.tracks}
    translations: dict[str, str] = {}
    for t in captions.tracks:
        for tl in t.translation_languages:
            if tl.code not in native_codes:
                translations.setdefault(tl.code, tl.name)

    return jsonify(
        {
            "videoId": video_id,
            "language": language_info,
            "isGenerated": track.is_generated,
            "isTranslated": translate_to is not None,
            "availableLanguages": [
                {"code": t.language_code, "name": t.language_name, "generated": t.is_generated}
                for t in captions.tracks
            ],
            "translationLanguages": [
                {"code": code, "name": name} for code, name in sorted(translations.items())
            ],
            "segments": [
                {"start": s.start, "duration": s.duration, "text": s.text} for s in segments
            ],
        }
    )


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description="YouTube Transcript Exporter")
    cli.add_argument(
        "--dev",
        action="store_true",
        help="run the development server (debug mode, auto-reload on file changes)",
    )
    cli.add_argument("--host", default="0.0.0.0", help="interface to bind (default: 0.0.0.0)")
    cli.add_argument("--port", type=int, default=5000, help="port to listen on (default: 5000)")
    args = cli.parse_args()

    app.run(host=args.host, port=args.port, debug=args.dev, use_reloader=args.dev)
