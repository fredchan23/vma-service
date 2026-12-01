# Planted-fault catalogue

Written after the suite was green with `FAULTS` empty (REQ-FLT-03). The tests were written from the spec, not
from this list. Each fault is one guarded change in the analytics service, off by default; the registry is
`sut/analytics-service/app/faults.py` and the workflow is `.github/workflows/faults-matrix.yml`
(locally: `bash scripts/faults-matrix.sh`).

**Score: 8 of 8 planted faults caught** (measured 2026-12-01). One was missed on the first run and is
explained below.

| Fault | Planted defect | Where | Spec | First failing test in the matrix run |
|-------|----------------|-------|------|--------------------------------------|
| `end-frame-off-by-one` | an event's `end_frame` is one past its last motion frame | `detector.build_events` | REQ-DET-04 | `test_concurrency::test_eight_jobs_...own_results` |
| `ms-floor` | frame timestamps are floored instead of rounded half up | `detector.frame_to_ms` | REQ-DET-07 | `test_concurrency::test_eight_jobs_...own_results` |
| `merge-gap-5` | segments merge across a gap of 5 frames instead of 4 | `detector.build_events` | REQ-DET-05 | `test_concurrency::test_eight_jobs_...own_results` |
| `bbox-first-frame-only` | an event's bbox is its first motion frame's boxes, not the union | `detector.build_events` | REQ-DET-06 | `test_detector_segments::test_event_bbox_is_union_of_every_contour_of_every_motion_frame_in_merged_segment` |
| `threshold-off-by-one` | a pixel difference equal to the threshold counts as motion | `detector.difference_mask` | REQ-DET-02 | `test_detector_core::test_difference_equal_to_threshold_is_not_motion_but_one_more_is` |
| `drop-last-event` | the last event of a job is never sent to the event store | `runner._process` | REQ-STORE-01 | `test_concurrency::test_eight_jobs_...own_results` |
| `retry-new-event-ids` | a retried post carries fresh event ids, bypassing idempotency | `store_client.post_events` | REQ-STORE-02 | `test_store_client::test_every_retry_resends_the_same_events_with_the_same_ids` |
| `progress-not-updated` | `frames_processed` is not written while a job runs (only at the end) | `runner._frames_with_progress` | REQ-API-02 | `test_progress::test_frames_processed_advances_while_the_job_runs_...` |

The matrix stops at the first failure (`-x`), so the test named is the first one to fail, not the only one.
Several faults are caught by many tests; for example the detection faults also fail the ground-truth tier
tests.

## The one that got through

`progress-not-updated` stayed green on the first run (1288 passed). Nothing observed a job while it ran:
jobs finish in milliseconds in the normal stack, and every earlier test looked at the final state. The gap
was closed with a new test written from REQ-API-02 (`tests/api/test_progress.py`: `frames_processed` never
goes backwards, shows several distinct values while a slowed-down job runs, and ends at the clip's frame
count). With the fault on, that test now fails; with `FAULTS` empty it passes.

Spec note: REQ-API-02 names the field but does not say a running job must report progress. The test reads it
that way.

## Limits of this score

- 8 faults is a small sample, and I chose them knowing the detector and the tests. A score of 8 of 8 shows
  the suite is not blind to these classes of defect; it does not measure how many unplanted defects remain.
- Faults are switched on for the whole run. Defects that appear only under a particular timing or load are
  not represented here (the kill tests in `docs/rca/RCA-001.md` cover the failure side).
