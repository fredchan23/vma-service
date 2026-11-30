"""Pure motion detection on decoded frames: no I/O, no clock, no globals (REQ-DET-01..03).

Pipeline per frame pair: grayscale, Gaussian blur, absolute difference from the previous frame,
binary threshold, dilate, external contours. A frame is a motion frame when at least one contour
reaches the minimum area. Frame 0 has no predecessor and is never a motion frame.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import cv2
import numpy as np

BLUR_KERNEL = (5, 5)
DILATE_KERNEL = np.ones((3, 3), dtype=np.uint8)
DILATE_ITERATIONS = 2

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
