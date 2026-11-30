"""Who may fetch a video's files, and how the token rides along.

Files live under MEDIA_ROOT/<id>/: `source.<ext>` is the original upload and is
never served over HTTP; `hls/` holds the playlists and segments; `poster.jpg`,
`sprite.jpg` and `thumbs.vtt` sit beside the source.
"""
from pathlib import Path

from werkzeug.security import safe_join

from modules import signing, videos

# The only files beside the source that may leave the disk.
THUMBNAIL_FILES = ("poster.jpg", "sprite.jpg", "thumbs.vtt")

# Content types for everything the player asks for.
MIME_TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".ts": "video/mp2t",
    ".jpg": "image/jpeg",
    ".vtt": "text/vtt",
}

# Everything is viewer specific (the URL carries a token), so nothing may sit
# in a shared cache.
CACHE_CONTROL = "private, no-store"


def mime_type(path):
    """Content type for a media file, from its extension."""
    return MIME_TYPES.get(Path(path).suffix.lower(), "application/octet-stream")


def resolve(root, filename):
    """Absolute path of `filename` inside `root`, or None when it escapes it."""
    joined = safe_join(str(root), filename)
    return Path(joined) if joined else None


def can_watch(video, user_id, token):
    """Owner session, a public video, or a valid unexpired token.

    `unlisted` needs a token like `private` does; the watch page mints one per
    page view, so anyone holding the page address can play it.
    """
    if video is None:
        return False
    if user_id is not None and videos.is_owner(video, user_id):
        return True
    if video.get("privacy") == "public":
        return True
    return signing.verify(str(video["_id"]), token)


def can_open_page(video, user_id, token):
    """The watch page rule: `can_watch` plus `unlisted`.

    An unlisted video's page address is the secret, so anyone who opens it
    gets a freshly minted token for the media files.
    """
    if video is not None and video.get("privacy") == "unlisted":
        return True
    return can_watch(video, user_id, token)


def with_token(uri, token):
    """Add the token to one playlist or WebVTT URI, keeping any #xywh fragment."""
    if not token:
        return uri
    base, marker, fragment = uri.partition("#")
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}t={token}{marker}{fragment}"


def rewrite_uris(text, token):
    """Add the token to every URI line of a playlist or WebVTT file.

    Blank lines, playlist tags (`#EXT...`), the `WEBVTT` header and WebVTT cue
    timing lines (`00:00:00.000 --> 00:00:10.000`) are left alone; only URI
    lines get the token.
    """
    if not token:
        return text
    return "\n".join(
        with_token(line, token) if _is_uri_line(line) else line
        for line in text.split("\n")
    )


def _is_uri_line(line):
    return bool(line) and not line.startswith(("#", "WEBVTT")) and "-->" not in line
