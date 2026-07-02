"""YouTube Transcript Exporter — Flask backend.

Serves the single-page frontend and exposes a small JSON API that fetches
time-coded transcripts for a given YouTube video URL.
"""

import re

from flask import Flask, jsonify, request, send_from_directory
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    CouldNotRetrieveTranscript,
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
)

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

    api = YouTubeTranscriptApi()
    try:
        transcript_list = api.list(video_id)

        # Collect every available transcript track for the language picker.
        available = [
            {
                "code": t.language_code,
                "name": t.language,
                "generated": t.is_generated,
            }
            for t in transcript_list
        ]

        if language:
            transcript = transcript_list.find_transcript([language])
        else:
            # Prefer a manually created transcript, falling back to generated.
            transcript = None
            for t in transcript_list:
                if not t.is_generated:
                    transcript = t
                    break
            if transcript is None:
                transcript = next(iter(transcript_list))

        fetched = transcript.fetch()
    except TranscriptsDisabled:
        return jsonify({"error": "Transcripts are disabled for this video."}), 404
    except NoTranscriptFound:
        return jsonify({"error": "No transcript found for the requested language."}), 404
    except VideoUnavailable:
        return jsonify({"error": "This video is unavailable (private, deleted, or region-locked)."}), 404
    except CouldNotRetrieveTranscript as exc:
        name = exc.__class__.__name__
        if name in ("RequestBlocked", "IpBlocked"):
            message = (
                "YouTube blocked this request. This usually happens when the app "
                "runs on a cloud/data-center IP. Try running it from a residential network."
            )
        else:
            message = f"Could not retrieve the transcript ({name})."
        return jsonify({"error": message}), 502
    except StopIteration:
        return jsonify({"error": "This video has no transcripts."}), 404

    segments = [
        {"start": s.start, "duration": s.duration, "text": s.text}
        for s in fetched
    ]

    return jsonify(
        {
            "videoId": video_id,
            "language": {"code": fetched.language_code, "name": fetched.language},
            "isGenerated": fetched.is_generated,
            "availableLanguages": available,
            "segments": segments,
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
