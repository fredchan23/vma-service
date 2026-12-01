"""Planted-fault registry (REQ-FLT-01, REQ-FLT-02).

`FAULTS` is a comma-separated list of names. Every name must be registered here, the one place
fault names are defined; an unknown name fails startup loudly rather than being ignored, because a
typo would otherwise run the "faulty" build as the correct one and hide a missed defect.

With `FAULTS` empty the service behaves exactly as specified. Each registered fault plants one
defect, guarded by `enabled(name)` at the point where it changes behaviour (REQ-FLT-02).
"""

import os

# name -> what the planted defect does. Flags are added by the tasks that plant them.
REGISTRY: dict[str, str] = {
    # Detection (task 5.2)
    "end-frame-off-by-one": "an event's end_frame is one past its last motion frame",
    "ms-floor": "frame timestamps are floored instead of rounded half up",
    "merge-gap-5": "segments merge across a gap of 5 frames instead of 4",
    "bbox-first-frame-only": "an event's bbox is its first motion frame's boxes, not the union",
    "threshold-off-by-one": "a pixel difference equal to the threshold counts as motion",
    # Pipeline (task 5.3)
    "drop-last-event": "the last event of a job is never sent to the event store",
    "retry-new-event-ids": "a retried post carries fresh event ids, bypassing idempotency",
    "progress-not-updated": "frames_processed is not written while a job runs (only at the end)",
}


class UnknownFault(ValueError):
    """FAULTS (or a call in code) named a fault that is not in the registry."""


def parse(raw: str | None, registry: dict[str, str] | None = None) -> frozenset[str]:
    """Split a FAULTS value into a set of registered names; unknown names raise."""
    known = REGISTRY if registry is None else registry
    names = {part.strip() for part in (raw or "").split(",") if part.strip()}
    unknown = sorted(names - known.keys())
    if unknown:
        raise UnknownFault(
            f"unknown fault name(s) in FAULTS: {', '.join(unknown)}; "
            f"known: {', '.join(sorted(known)) or '(none)'}"
        )
    return frozenset(names)


def active() -> frozenset[str]:
    """The faults the environment enables right now (read on every call, so tests can change it)."""
    return parse(os.environ.get("FAULTS"))


def enabled(name: str) -> bool:
    """True if fault `name` is on. Asking about an unregistered name is a programming error."""
    if name not in REGISTRY:
        raise UnknownFault(f"{name!r} is not a registered fault")
    return name in active()
