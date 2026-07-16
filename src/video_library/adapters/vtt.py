"""VTT parsing into canonical segments."""

from __future__ import annotations

import re

from video_library.models import Segment

_TIMESTAMP = re.compile(
    r"^(?P<start>\d{2}:\d{2}:\d{2}\.\d{3})\s+-->\s+(?P<end>\d{2}:\d{2}:\d{2}\.\d{3})"
)
_TAG = re.compile(r"<[^>]+>")


def timestamp_ms(value: str) -> int:
    hours, minutes, rest = value.split(":")
    seconds, milliseconds = rest.split(".")
    return (
        int(hours) * 3_600_000 + int(minutes) * 60_000 + int(seconds) * 1_000 + int(milliseconds)
    )


def parse_vtt(text: str) -> list[Segment]:
    """Parse VTT cues into segments, dropping inline styling tags.

    Auto-caption VTT carries karaoke-style `<00:00:01.000><c>word</c>` markup and
    rolling duplicate cues. The tags are stripped here; the duplication is left
    alone on purpose — it inflates the character count but not the meaning, which
    is exactly why coverage is measured against video duration rather than
    characters, and why the transcript hash normalizes the text.
    """
    segments: list[Segment] = []
    lines = iter(text.replace("﻿", "").splitlines())
    for line in lines:
        match = _TIMESTAMP.match(line.strip())
        if not match:
            continue
        cue_lines: list[str] = []
        for cue_line in lines:
            if not cue_line.strip():
                break
            cue_lines.append(cue_line.strip())

        start = timestamp_ms(match.group("start"))
        end = timestamp_ms(match.group("end"))
        cue_text = _TAG.sub("", " ".join(cue_lines)).strip()
        segments.append(Segment(start_ms=start, duration_ms=max(0, end - start), text=cue_text))
    return segments
