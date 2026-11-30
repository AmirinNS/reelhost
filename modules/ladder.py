"""The quality ladder. Rungs are heights; the width follows the source."""

# 360p, 720p and 1080p H.264 rungs with ceilings of roughly 0.8, 2.4 and 4.8 Mb/s;
# sources are cited in the plan's "Streaming settings and sources" section. The name doubles as the URL path segment and ffmpeg's %v
# substitution, so a variant directory reads "v720p/". The bitrate is a ceiling
# on top of CRF 23, and it is what lets ffmpeg write the master playlist when a
# source has no audio stream to carry the bandwidth.
RUNGS = (
    {"name": "360p", "height": 360, "bitrate": 800},
    {"name": "720p", "height": 720, "bitrate": 2400},
    {"name": "1080p", "height": 1080, "bitrate": 4800},
)

# A source that falls between two rungs gets one extra rung at its own height,
# never above this. A 900p source therefore keeps 720p as its top rung instead
# of gaining a bespoke 900p one, and a source already at or above the tallest
# rung keeps the standard ladder untouched.
SOURCE_RUNG_MAX_HEIGHT = 480


def ladder_for(height):
    """Return the rungs to encode for a source `height` pixels tall, lowest first."""
    top = RUNGS[-1]["height"]
    rungs = [dict(rung) for rung in RUNGS if rung["height"] <= height]
    known = {rung["height"] for rung in rungs}
    if height < top and height not in known:
        extra = min(height, SOURCE_RUNG_MAX_HEIGHT)
        if extra not in known:
            rungs.append({
                "name": f"{extra}p",
                "height": extra,
                "bitrate": _ceiling_for(extra),
            })
    return sorted(rungs, key=lambda rung: rung["height"])


def _ceiling_for(height):
    """Bandwidth ceiling for a source-height rung, borrowed from the closest
    standard rung so a bespoke rung never out-consumes its neighbour."""
    closest = min(RUNGS, key=lambda rung: abs(rung["height"] - height))
    return closest["bitrate"]
