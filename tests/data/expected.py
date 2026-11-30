"""Independent oracle: expected motion events computed from clip definitions only.

Implements REQ-DET-03/04/05/07 from the spec and never imports or mirrors SUT code. Pixel
bounding boxes (REQ-DET-06) depend on blur and dilation, so they are checked elsewhere against
the box geometry, not predicted here.
"""

from __future__ import annotations

import math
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
    """floor(frame * 1000 / fps + 0.5) with fps as OpenCV reports it (REQ-DET-07).

    OpenCV hands back a double, so the oracle converts to float too. Exact fractions would
    differ at ties: at 24000/1001 fps frame 12 is exactly 500.5 ms (exact: 501), but the double
    for that rate gives 500.49999999999994 (float: 500).
    """
    return math.floor(frame * 1000 / float(fps) + 0.5)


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


# --------------------------------------------------------------------------- clip geometry
# REQ-DET-02 presets, copied from the spec on purpose (the oracle must not import SUT code).
MIN_AREA = {"low": 2000, "medium": 800, "high": 300}
BOX_X0 = 10  # x of a box on its segment's first frame
DILATION_ALLOWANCE = 4  # px the detector's dilate step may grow a blob on each side


def changed_area(seg: dict, box: dict) -> int:
    """Pixels in the smallest changed blob in a frame while the segment is on screen."""
    if not seg.get("moving", True) or seg["first"] == seg["last"]:
        return box["w"] * box["h"]
    return min(box["speed"], box["w"]) * box["h"]


def geometry_problems(clip: dict) -> list[str]:
    """Why the clip's boxes would not give the detections the oracle expects (empty = fine)."""
    problems: list[str] = []
    box = clip["box"]
    if box["h"] > clip["height"] or box["w"] > clip["width"]:
        problems.append("box larger than frame")
    for seg in clip["segments"]:
        steps = seg["last"] - seg["first"] if seg.get("moving", True) else 0
        if BOX_X0 + box["speed"] * steps + box["w"] > clip["width"]:
            problems.append(f"box leaves frame in segment {seg['first']}..{seg['last']}")
        smallest = changed_area(seg, box)
        grown_w = box["w"] + 2 * DILATION_ALLOWANCE
        if seg.get("moving", True) and seg["first"] != seg["last"] and box["speed"] <= grown_w:
            grown_w += box["speed"]  # old and new positions touch after dilation: one big blob
        largest = grown_w * (box["h"] + 2 * DILATION_ALLOWANCE)
        for name, min_area in MIN_AREA.items():
            if name in clip.get("detectable", SENSITIVITIES):
                if smallest < min_area:
                    problems.append(f"{name}: changed area {smallest} < min area {min_area}")
            elif largest >= min_area:
                problems.append(f"{name}: not detectable, but blob can reach {largest}")
    return problems
