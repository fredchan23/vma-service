"""Independent oracle: expected motion events computed from clip definitions only.

Implements REQ-DET-03/04/05/07 from the spec and never imports or mirrors SUT code. Pixel
bounding boxes (REQ-DET-06) depend on blur and dilation, so they are checked elsewhere against
the box geometry, not predicted here.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import yaml

CLIPS_PATH = Path(__file__).with_name("clips.yaml")
SENSITIVITIES = ("low", "medium", "high")
MERGE_GAP = 4  # REQ-DET-05: merge when next.start - prev.end - 1 <= 4


@dataclass(frozen=True)
class ExpectedEvent:
    start_frame: int
    end_frame: int
    start_ms: int
    end_ms: int


def parse_fps(value: int | float | str) -> Fraction:
    """Accept 25, 24.0 or a "30000/1001" fraction string."""
    return Fraction(value) if isinstance(value, str) else Fraction(value).limit_denominator(10**6)


def frame_to_ms(frame: int, fps: Fraction) -> int:
    """floor(frame * 1000 / fps + 0.5) in exact arithmetic (REQ-DET-07)."""
    exact = Fraction(frame * 1000) / fps + Fraction(1, 2)
    return exact.numerator // exact.denominator


def motion_frames(segments: list[dict], frames: int) -> set[int]:
    """Frames whose difference from the previous frame holds motion (REQ-DET-03/04)."""
    flagged: set[int] = set()
    for seg in segments:
        first, last = seg["first"], seg["last"]
        if seg.get("moving", True):
            flagged.update(range(first, last + 2))  # appears at first, moves, vanishes at last+1
        else:
            flagged.update((first, last + 1))  # only appearance and disappearance change pixels
    flagged.discard(0)  # frame 0 has no predecessor and is never a motion frame
    return {f for f in flagged if f < frames}


def runs(flagged: set[int]) -> list[tuple[int, int]]:
    """Group flagged frames into maximal consecutive (start, end) runs."""
    result: list[tuple[int, int]] = []
    for frame in sorted(flagged):
        if result and frame == result[-1][1] + 1:
            result[-1] = (result[-1][0], frame)
        else:
            result.append((frame, frame))
    return result


def merge(segments: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in segments:
        if merged and start - merged[-1][1] - 1 <= MERGE_GAP:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def expected_events(clip: dict, sensitivity: str) -> list[ExpectedEvent]:
    if sensitivity not in SENSITIVITIES:
        raise ValueError(f"unknown sensitivity {sensitivity!r}")
    if sensitivity not in clip.get("detectable", SENSITIVITIES):
        return []
    fps = parse_fps(clip["fps"])
    segments = merge(runs(motion_frames(clip["segments"], clip["frames"])))
    return [ExpectedEvent(s, e, frame_to_ms(s, fps), frame_to_ms(e, fps)) for s, e in segments]


def load_clips(path: Path = CLIPS_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["clips"]
