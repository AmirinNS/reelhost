"""The ffmpeg HLS encode. build_hls_command is pure, run_transcode executes it."""
import subprocess
from pathlib import Path

from sources.functions import tail

SEGMENT_SECONDS = 6
VIDEO_CODEC = "libx264"
PRESET = "medium"
CRF = "23"
PIX_FMT = "yuv420p"
AUDIO_CODEC = "aac"
AUDIO_BITRATE = "128k"
MASTER_PLAYLIST = "master.m3u8"
VARIANT_PLAYLIST = "index.m3u8"
SEGMENT_PATTERN = "seg_%05d.ts"


class TranscodeError(Exception):
    """ffmpeg failed. The message carries the stderr tail."""


def build_hls_command(src, out_dir, rungs, has_audio=True):
    """Return the ffmpeg argument list that writes one HLS variant per rung.

    One `-filter_complex` splits the source once and scales each copy to its
    rung height, preserving the source aspect ratio, so a portrait source is
    not letterboxed into landscape rungs. ffmpeg writes the master playlist
    itself, so the bandwidth and resolution in it come from the real encode.
    """
    if not rungs:
        raise ValueError("build_hls_command needs at least one rung")

    labels = "".join(f"[s{index}]" for index in range(len(rungs)))
    filters = [f"[0:v]split={len(rungs)}{labels}"]
    filters += [
        f"[s{index}]scale=-2:{rung['height']}[v{index}]"
        for index, rung in enumerate(rungs)
    ]

    command = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-filter_complex", ";".join(filters),
    ]
    for index in range(len(rungs)):
        command += ["-map", f"[v{index}]"]
    if has_audio:
        for _ in rungs:
            command += ["-map", "0:a:0"]
    command += ["-c:v", VIDEO_CODEC, "-preset", PRESET, "-crf", CRF, "-pix_fmt", PIX_FMT]
    # Without forced keyframes ffmpeg rounds segment boundaries to the source
    # GOP, so a 30 fps clip with a 250-frame GOP comes out as 8.33 s segments.
    command += ["-force_key_frames", f"expr:gte(t,n_forced*{SEGMENT_SECONDS})"]
    # CRF keeps the quality, the ceiling keeps the bandwidth predictable. It
    # also gives ffmpeg a bitrate to report, which is the only way the master
    # playlist gets written for a source with no audio stream.
    for index, rung in enumerate(rungs):
        ceiling = f"{rung['bitrate']}k"
        command += [
            f"-maxrate:v:{index}", ceiling,
            f"-bufsize:v:{index}", f"{rung['bitrate'] * 2}k",
        ]
    if has_audio:
        command += ["-c:a", AUDIO_CODEC, "-b:a", AUDIO_BITRATE]

    out = Path(out_dir)
    command += [
        "-f", "hls",
        "-hls_time", str(SEGMENT_SECONDS),
        "-hls_playlist_type", "vod",
        "-hls_segment_filename", str(out / "v%v" / SEGMENT_PATTERN),
        "-master_pl_name", MASTER_PLAYLIST,
        "-var_stream_map", _var_stream_map(rungs, has_audio),
        str(out / "v%v" / VARIANT_PLAYLIST),
    ]
    return command


def _var_stream_map(rungs, has_audio):
    entries = []
    for index, rung in enumerate(rungs):
        entry = f"v:{index}"
        if has_audio:
            entry += f",a:{index}"
        entry += f",name:{rung['name']}"
        entries.append(entry)
    return " ".join(entries)


def run_transcode(src, out_dir, rungs, has_audio=True):
    """Run the encode. Raises TranscodeError with the stderr tail on failure."""
    command = build_hls_command(src, out_dir, rungs, has_audio)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise TranscodeError(
            tail(result.stderr) or f"ffmpeg exited with status {result.returncode}"
        )
