"""Sensitivity presets (REQ-DET-02): frame-difference threshold and minimum contour area in px.

Values come from the spec and are frozen after tuning against the synthetic clips.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    threshold: int
    min_area: int


PRESETS: dict[str, Preset] = {
    "low": Preset(threshold=40, min_area=2000),
    "medium": Preset(threshold=25, min_area=800),
    "high": Preset(threshold=15, min_area=300),
}


def get_preset(name: str) -> Preset:
    """Return the preset for a sensitivity name; raises ValueError for an unknown name."""
    try:
        return PRESETS[name]
    except KeyError:
        raise ValueError(
            f"unknown sensitivity {name!r}; expected one of {sorted(PRESETS)}"
        ) from None
