"""YouTube Transcript Exporter — Flask backend.

Serves the single-page frontend and exposes a small JSON API that fetches
time-coded transcripts for a given YouTube video URL, using the in-repo
`transcripts` package (see PLAN.md for its design).
"""

import re

from flask import Flask, jsonify, request, send_from_directory

from transcripts import TranscriptError, fetch_segments, get_captions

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
    except TranscriptError as exc:
        return jsonify({"error": str(exc)}), exc.http_status

    if translate_to:
        translation = next(
            tl for tl in track.translation_languages if tl.code == translate_to
        )
        language_info = {"code": translation.code, "name": f"{translation.name} (translated)"}
    else:
        language_info = {"code": track.language_code, "name": track.language_name}

    return jsonify(
        {
            "videoId": video_id,
            "language": language_info,
            "isGenerated": track.is_generated,
            "availableLanguages": [
                {"code": t.language_code, "name": t.language_name, "generated": t.is_generated}
                for t in captions.tracks
            ],
            "segments": [
                {"start": s.start, "duration": s.duration, "text": s.text} for s in segments
            ],
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
