"""Pure motion detection on decoded frames: no I/O, no clock, no globals (REQ-DET-01..07).

Pipeline per frame pair: grayscale, Gaussian blur, absolute difference from the previous frame,
binary threshold, dilate, external contours. A frame is a motion frame when at least one contour
reaches the minimum area. Frame 0 has no predecessor and is never a motion frame.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import cv2
import numpy as np

from app import faults

BLUR_KERNEL = (5, 5)
DILATE_KERNEL = np.ones((3, 3), dtype=np.uint8)
DILATE_ITERATIONS = 2

MERGE_GAP = 4  # REQ-DET-05

BBox = tuple[int, int, int, int]  # x, y, w, h


@dataclass(frozen=True)
class FrameMotion:
    """Result for one frame: the bounding boxes of its contours that reach the minimum area."""

    index: int
    boxes: tuple[BBox, ...] = ()

    @property
    def is_motion(self) -> bool:
        return bool(self.boxes)


def prepare(frame: np.ndarray) -> np.ndarray:
    """Grayscale (if needed) and blur one frame."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return cv2.GaussianBlur(gray, BLUR_KERNEL, 0)


def difference_mask(previous: np.ndarray, current: np.ndarray, threshold: int) -> np.ndarray:
    """Binary mask of pixels whose blurred difference exceeds `threshold`, then dilated.

    Both inputs are already prepared (grayscale and blurred). A difference equal to the
    threshold is not motion; one above it is.
    """
    diff = cv2.absdiff(previous, current)
    if faults.enabled("threshold-off-by-one"):  # planted defect, REQ-FLT-02
        threshold -= 1
    _, mask = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
    return cv2.dilate(mask, DILATE_KERNEL, iterations=DILATE_ITERATIONS)


def significant_boxes(mask: np.ndarray, min_area: int) -> tuple[BBox, ...]:
    """Bounding boxes of external contours whose contour area is at least `min_area`.

    Areas are not summed across contours: two small blobs never add up to one motion.
    """
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_area]
    return tuple(sorted(boxes))


def motion_frames(
    frames: Iterable[np.ndarray], *, threshold: int, min_area: int
) -> Iterator[FrameMotion]:
    """Yield one FrameMotion per input frame, in order. Frame 0 never has motion."""
    previous: np.ndarray | None = None
    for index, frame in enumerate(frames):
        current = prepare(frame)
        if previous is None:
            yield FrameMotion(index)
        else:
            mask = difference_mask(previous, current, threshold)
            yield FrameMotion(index, significant_boxes(mask, min_area))
        previous = current


@dataclass(frozen=True)
class Event:
    """One merged motion segment. Frames are 0-based and inclusive (REQ-DET-04)."""

    start_frame: int
    end_frame: int
    bbox: BBox


def union_bbox(boxes: Iterable[BBox]) -> BBox:
    """Smallest (x, y, w, h) rectangle containing every box (REQ-DET-06). Needs one or more."""
    boxes = list(boxes)
    left = min(x for x, _, _, _ in boxes)
    top = min(y for _, y, _, _ in boxes)
    right = max(x + w for x, _, w, _ in boxes)
    bottom = max(y + h for _, y, _, h in boxes)
    return (left, top, right - left, bottom - top)


def build_events(motion: Iterable[FrameMotion], merge_gap: int = MERGE_GAP) -> list[Event]:
    """Group motion frames into segments, merging when next.start - prev.end - 1 <= merge_gap.

    A segment is a run of consecutive motion frames; a single frame is a valid segment.
    The event bbox is the union of the boxes of every motion frame in the merged segment.
    """
    events: list[Event] = []
    start = end = -1
    boxes: list[BBox] = []
    first_boxes: tuple[BBox, ...] = ()

    if faults.enabled("merge-gap-5"):  # planted defect, REQ-FLT-02
        merge_gap = 5

    def close() -> None:
        if boxes:
            if faults.enabled("end-frame-off-by-one"):  # planted defect, REQ-FLT-02
                events.append(Event(start, end + 1, union_bbox(boxes)))
            elif faults.enabled("bbox-first-frame-only"):  # planted defect, REQ-FLT-02
                events.append(Event(start, end, union_bbox(first_boxes)))
            else:
                events.append(Event(start, end, union_bbox(boxes)))

    for frame in motion:
        if not frame.is_motion:
            continue
        if boxes and frame.index - end - 1 > merge_gap:
            close()
            boxes = []
        if not boxes:
            start = frame.index
            first_boxes = frame.boxes
        end = frame.index
        boxes.extend(frame.boxes)
    close()
    return events


def detect(
    frames: Iterable[np.ndarray], *, threshold: int, min_area: int, merge_gap: int = MERGE_GAP
) -> list[Event]:
    """Frames in, merged motion events out."""
    return build_events(motion_frames(frames, threshold=threshold, min_area=min_area), merge_gap)


def frame_to_ms(frame: int, fps: float) -> int:
    """Timestamp of a frame in ms: floor(frame * 1000 / fps + 0.5) (REQ-DET-07).

    A frame timestamp, not a duration, and never wall-clock time.
    """
    if faults.enabled("ms-floor"):  # planted defect, REQ-FLT-02
        return math.floor(frame * 1000 / fps)
    return math.floor(frame * 1000 / fps + 0.5)
