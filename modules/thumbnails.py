"""Poster frame, scrub-preview sprite sheet and its WebVTT index."""
import math
import subprocess
from pathlib import Path

from sources.functions import tail

POSTER_WIDTH = 1280
TILE_WIDTH = 160
COLUMNS = 10
INTERVAL = 10
POSTER_FILE = "poster.jpg"
SPRITE_FILE = "sprite.jpg"
VTT_FILE = "thumbs.vtt"


class ThumbnailError(Exception):
    """ffmpeg failed while making the poster or the sprite sheet."""


def tile_size(width, height, tile_width=TILE_WIDTH):
    """Return one tile's (width, height), never wider than the source.

    The height keeps the source aspect ratio and stays even, so the scale
    filter is not left to round it for us.
    """
    w = min(tile_width, width)
    h = max(2, (round(w * height / width) // 2) * 2)
    return w, h


def frame_count(duration, interval=INTERVAL):
    """Frames the sprite holds: one every `interval` seconds, at least one."""
    return max(1, math.ceil(duration / interval))


def sprite_rows(count, columns=COLUMNS):
    """Rows needed to lay `count` tiles out `columns` wide."""
    return max(1, math.ceil(count / columns))


def build_poster_command(src, out_dir, duration, source_width, poster_width=POSTER_WIDTH):
    """Grab the frame at 10 percent of the duration as the poster."""
    stamp = max(0.0, duration * 0.1)
    width = min(poster_width, source_width)
    return [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{stamp:.3f}",
        "-i", str(src),
        "-frames:v", "1",
        "-vf", f"scale={width}:-2",
        "-q:v", "3",
        str(Path(out_dir) / POSTER_FILE),
    ]


def build_sprite_command(src, out_dir, tile_width, tile_height, rows,
                         columns=COLUMNS, interval=INTERVAL):
    """Cut one frame every `interval` seconds into a `columns`-wide sprite sheet."""
    return [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-vf", (
            f"fps=1/{interval}:eof_action=pass,"
            f"scale={tile_width}:{tile_height},"
            f"tile={columns}x{rows}"
        ),
        "-frames:v", "1",
        "-q:v", "3",
        str(Path(out_dir) / SPRITE_FILE),
    ]


def build_vtt(duration, tile_width, tile_height, interval=INTERVAL, columns=COLUMNS):
    """Return the WebVTT text that points each cue at its tile in the sprite."""
    lines = ["WEBVTT", ""]
    for index in range(frame_count(duration, interval)):
        start = index * interval
        end = min((index + 1) * interval, duration)
        x = (index % columns) * tile_width
        y = (index // columns) * tile_height
        lines.append(f"{_vtt_time(start)} --> {_vtt_time(end)}")
        lines.append(f"{SPRITE_FILE}#xywh={x},{y},{tile_width},{tile_height}")
        lines.append("")
    return "\n".join(lines)


def make_thumbnails(src, out_dir, duration, width, height):
    """Write poster.jpg, sprite.jpg and thumbs.vtt into out_dir."""
    tile_width, tile_height = tile_size(width, height)
    _run(build_poster_command(src, out_dir, duration, width))
    _run(build_sprite_command(
        src, out_dir, tile_width, tile_height, sprite_rows(frame_count(duration))
    ))
    (Path(out_dir) / VTT_FILE).write_text(
        build_vtt(duration, tile_width, tile_height), encoding="utf-8"
    )


def _run(command):
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ThumbnailError(tail(result.stderr) or "ffmpeg failed")


def _vtt_time(seconds):
    milliseconds = round(seconds * 1000)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"
