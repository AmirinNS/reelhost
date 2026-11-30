"""ffprobe wrapper. Returns the facts the transcoding pipeline needs."""
import json
import subprocess

from sources.functions import tail


class InvalidMedia(Exception):
    """The file has no decodable video stream, so nothing can be encoded."""


def probe(path):
    """Return duration, width, height and has_audio for a media file.

    Raises InvalidMedia when ffprobe cannot read the file or it carries no
    video stream.
    """
    command = [
        "ffprobe",
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise InvalidMedia(tail(result.stderr, lines=5) or "ffprobe could not read this file")
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidMedia("ffprobe returned output that is not JSON") from exc
    return _describe(data)


def _describe(data):
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise InvalidMedia("this file has no video stream")
    duration = _duration(data, video)
    if duration <= 0:
        raise InvalidMedia("this file has no duration")
    return {
        "duration": duration,
        "width": int(video["width"]),
        "height": int(video["height"]),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def _duration(data, video):
    """Prefer the container duration, fall back to the video stream's."""
    for candidate in (data.get("format", {}).get("duration"), video.get("duration")):
        try:
            value = float(candidate)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return 0.0
