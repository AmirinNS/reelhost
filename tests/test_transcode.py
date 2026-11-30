"""build_hls_command(): the ffmpeg argument list, audio and no-audio cases."""

import pytest

from modules.ladder import ladder_for
from modules.transcode import build_hls_command

SRC = "/tmp/source.mp4"
OUT = "/tmp/out"


def _command(rungs, has_audio=True):
    return build_hls_command(SRC, OUT, rungs, has_audio)


def _value(command, flag):
    return command[command.index(flag) + 1]


def test_output_paths_and_playlist_settings():
    command = _command(ladder_for(480))
    assert command[:2] == ["ffmpeg", "-y"]
    assert _value(command, "-i") == SRC
    assert _value(command, "-f") == "hls"
    assert _value(command, "-hls_time") == "6"
    assert _value(command, "-hls_playlist_type") == "vod"
    assert _value(command, "-hls_segment_filename") == f"{OUT}/v%v/seg_%05d.ts"
    assert _value(command, "-master_pl_name") == "master.m3u8"
    assert command[-1] == f"{OUT}/v%v/index.m3u8"


def test_one_split_and_one_scale_per_rung():
    command = _command(ladder_for(480))
    filter_complex = _value(command, "-filter_complex")
    assert filter_complex.startswith("[0:v]split=2[s0][s1];")
    assert "[s0]scale=-2:360[v0]" in filter_complex
    assert "[s1]scale=-2:480[v1]" in filter_complex


def test_a_single_rung_still_uses_a_split():
    command = _command(ladder_for(240))
    assert "[0:v]split=1[s0];" in _value(command, "-filter_complex")


def test_encoder_settings():
    command = _command(ladder_for(360))
    assert _value(command, "-c:v") == "libx264"
    assert _value(command, "-preset") == "medium"
    assert _value(command, "-crf") == "23"
    assert _value(command, "-pix_fmt") == "yuv420p"
    assert _value(command, "-force_key_frames") == "expr:gte(t,n_forced*6)"


def test_each_rung_gets_a_bandwidth_ceiling():
    command = _command(ladder_for(1080))
    for index, ceiling in enumerate(("800k", "2400k", "4800k")):
        assert command[command.index(f"-maxrate:v:{index}") + 1] == ceiling
        assert command[command.index(f"-bufsize:v:{index}") + 1] == f"{int(ceiling[:-1]) * 2}k"


def test_audio_case_maps_and_encodes_one_audio_stream_per_rung():
    command = _command(ladder_for(480), True)
    assert command.count("-map") == 4          # two video, two audio
    assert command.count("0:a:0") == 2
    assert _value(command, "-c:a") == "aac"
    assert _value(command, "-b:a") == "128k"
    assert _value(command, "-var_stream_map") == "v:0,a:0,name:360p v:1,a:1,name:480p"


def test_no_audio_case_omits_audio_entirely():
    command = _command(ladder_for(480), False)
    assert command.count("-map") == 2
    assert "0:a:0" not in command
    assert "-c:a" not in command
    assert "-b:a" not in command
    assert _value(command, "-var_stream_map") == "v:0,name:360p v:1,name:480p"


def test_var_stream_map_names_every_rung():
    stream_map = _value(_command(ladder_for(1080), True), "-var_stream_map")
    assert "name:360p" in stream_map
    assert "name:720p" in stream_map
    assert "name:1080p" in stream_map


def test_an_empty_rung_list_is_rejected():
    with pytest.raises(ValueError):
        build_hls_command(SRC, OUT, [], True)
