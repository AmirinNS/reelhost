"""probe(): duration, size and audio, plus rejection of a fake video."""

import pytest

from modules.media_probe import InvalidMedia, probe


def test_probe_reports_duration_size_and_audio(make_clip):
    info = probe(make_clip(duration=12, size="320x240"))
    assert info["duration"] == pytest.approx(12.0, abs=0.2)
    assert info["width"] == 320
    assert info["height"] == 240
    assert info["has_audio"] is True


def test_probe_reports_a_video_without_audio(make_clip):
    info = probe(make_clip("silent.mp4", duration=8, audio=False))
    assert info["has_audio"] is False
    assert (info["width"], info["height"]) == (320, 240)
    assert info["duration"] == pytest.approx(8.0, abs=0.2)


def test_probe_reads_a_portrait_size(make_clip):
    info = probe(make_clip("portrait.mp4", size="108x192", duration=6))
    assert (info["width"], info["height"]) == (108, 192)


def test_probe_rejects_a_text_file_renamed_mp4(not_a_video):
    with pytest.raises(InvalidMedia):
        probe(not_a_video)


def test_probe_rejects_a_missing_file(tmp_path):
    with pytest.raises(InvalidMedia):
        probe(tmp_path / "missing.mp4")
