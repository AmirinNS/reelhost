"""Poster, sprite sheet and the WebVTT that indexes it."""

import json
import subprocess

from modules import thumbnails


def _image_size(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-print_format", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    stream = json.loads(result.stdout)["streams"][0]
    return stream["width"], stream["height"]


def test_vtt_lists_one_cue_per_ten_seconds():
    text = thumbnails.build_vtt(25, 160, 120)
    lines = text.splitlines()
    assert lines[0] == "WEBVTT"
    assert lines[1] == ""
    cues = [index for index, line in enumerate(lines) if "-->" in line]
    assert len(cues) == 3
    assert lines[cues[0] + 1] == "sprite.jpg#xywh=0,0,160,120"
    assert lines[cues[1] + 1] == "sprite.jpg#xywh=160,0,160,120"
    assert lines[cues[2] + 1] == "sprite.jpg#xywh=320,0,160,120"


def test_the_last_cue_ends_at_the_duration():
    assert "00:00:20.000 --> 00:00:25.000" in thumbnails.build_vtt(25, 160, 120)


def test_a_cue_covers_a_whole_interval_when_the_duration_allows_it():
    assert "00:00:00.000 --> 00:00:10.000" in thumbnails.build_vtt(25, 160, 120)


def test_the_sprite_wraps_after_ten_columns():
    text = thumbnails.build_vtt(115, 160, 120)
    assert "sprite.jpg#xywh=0,120,160,120" in text        # 12th frame, second row


def test_a_short_video_gets_a_single_cue():
    text = thumbnails.build_vtt(4, 160, 120)
    assert text.count("-->") == 1
    assert "00:00:00.000 --> 00:00:04.000" in text


def test_tile_size_keeps_the_source_aspect_ratio():
    assert thumbnails.tile_size(320, 240) == (160, 120)
    assert thumbnails.tile_size(1080, 1920) == (160, 284)


def test_tile_size_never_upscales_a_small_source():
    assert thumbnails.tile_size(100, 100) == (100, 100)


def test_sprite_rows_lays_the_tiles_out_ten_wide():
    assert thumbnails.sprite_rows(3) == 1
    assert thumbnails.sprite_rows(11) == 2


def test_make_thumbnails_writes_a_ten_column_sheet_matching_the_vtt(
    make_clip, tmp_path
):
    """The generated sheet has exactly one tile per VTT cue, ten per row."""
    clip = make_clip("sheet.mp4", duration=25, size="320x240")
    thumbnails.make_thumbnails(clip, tmp_path, 25.0, 320, 240)

    assert (tmp_path / "poster.jpg").exists()
    assert (tmp_path / "thumbs.vtt").exists()
    assert _image_size(tmp_path / "sprite.jpg") == (1600, 120)   # 3 tiles, 1 row

    vtt = (tmp_path / "thumbs.vtt").read_text(encoding="utf-8")
    assert vtt.count("-->") == 3
    assert vtt.count("sprite.jpg#xywh=") == 3
    assert "sprite.jpg#xywh=0,0,160,120" in vtt
    assert "sprite.jpg#xywh=320,0,160,120" in vtt
