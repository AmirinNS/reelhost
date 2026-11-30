"""Expiring HMAC-SHA256 tokens that authorise playback of one video.

A token rides in the `t` query parameter of every media URL (playlists,
segments, poster, sprite and WebVTT), so playback keeps working without
cookies and the files on disk never hold a token. The key is read from
`sources.config` at call time so a deployment can rotate it without a code
change.
"""
import hashlib
import hmac
import time

from sources import config

# The signed message is "video_id|expires_at".
MESSAGE_SEPARATOR = "|"
# A token reads "<expires_at>.<signature>", so a verifier learns the expiry
# from the token itself and never trusts a client-supplied timestamp.
TOKEN_DELIMITER = "."


def _digest(video_id, expires_at):
    message = f"{video_id}{MESSAGE_SEPARATOR}{expires_at}".encode()
    return hmac.new(config.SIGNING_KEY.encode(), message, hashlib.sha256).hexdigest()


def _same(expected, supplied):
    """Constant-time comparison that never raises on odd input."""
    return hmac.compare_digest(expected.encode(), supplied.encode("utf-8", "replace"))


def expires_in(seconds):
    """Unix timestamp `seconds` from now."""
    return int(time.time()) + int(seconds)


def sign(video_id, expires_at):
    """Return the token that plays this video until `expires_at` (unix seconds)."""
    return f"{int(expires_at)}{TOKEN_DELIMITER}{_digest(video_id, expires_at)}"


def verify(video_id, token):
    """True when the token is well formed, unexpired and signed for this video."""
    raw_expires, delimiter, signature = str(token or "").partition(TOKEN_DELIMITER)
    if not delimiter or not signature:
        return False
    try:
        expires_at = int(raw_expires)
    except ValueError:
        return False
    if expires_at < time.time():
        return False
    return _same(_digest(video_id, expires_at), signature)
