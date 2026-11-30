"""Expiring HMAC-SHA256 tokens for signed video links."""
import hashlib
import hmac
import time

import pytest

from modules import signing
from sources import config
from sources.config import SIGNING_KEY

VIDEO_ID = "6748c1f0a1b2c3d4e5f60718"
FUTURE = 1_800_000_000


def _expired():
    return int(time.time()) - 1


def test_a_token_verifies_for_the_video_it_was_signed_for():
    assert signing.verify(VIDEO_ID, signing.sign(VIDEO_ID, signing.expires_in(60)))


def test_the_signature_is_hmac_sha256_over_id_and_expiry():
    """The wire format is <expires_at>.<hmac of "video_id|expires_at">."""
    expected = hmac.new(
        SIGNING_KEY.encode(), f"{VIDEO_ID}|{FUTURE}".encode(), hashlib.sha256
    ).hexdigest()
    assert signing.sign(VIDEO_ID, FUTURE) == f"{FUTURE}.{expected}"


def test_an_expired_token_fails():
    assert not signing.verify(VIDEO_ID, signing.sign(VIDEO_ID, _expired()))


def test_a_token_for_another_video_fails():
    token = signing.sign(VIDEO_ID, signing.expires_in(60))
    assert not signing.verify("another-video-id", token)


def test_a_tampered_signature_fails():
    token = signing.sign(VIDEO_ID, signing.expires_in(60))
    last = "0" if token[-1] != "0" else "1"
    assert not signing.verify(VIDEO_ID, token[:-1] + last)


def test_a_tampered_expiry_fails():
    """Stretching the expiry without the key must not buy extra time."""
    _, _, signature = signing.sign(VIDEO_ID, signing.expires_in(60)).partition(".")
    forged = f"{int(time.time()) + 3600}.{signature}"
    assert not signing.verify(VIDEO_ID, forged)


def test_a_token_signed_with_another_key_fails(monkeypatch):
    token = signing.sign(VIDEO_ID, signing.expires_in(60))
    monkeypatch.setattr(config, "SIGNING_KEY", "a-different-signing-key")
    assert not signing.verify(VIDEO_ID, token)


@pytest.mark.parametrize("token", [
    "", None, ".", "abc", "123.", ".deadbeef", "not-a-number.deadbeef", "1.zz",
])
def test_a_malformed_token_fails(token):
    assert not signing.verify(VIDEO_ID, token)


def test_expires_in_counts_from_now():
    before = int(time.time())
    assert before + 3600 <= signing.expires_in(3600) <= before + 3601
