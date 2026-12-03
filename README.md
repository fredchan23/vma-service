# Video Motion Analytics: SUT and Test Portfolio

[![CI](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml/badge.svg)](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml)
[![Faults matrix](https://github.com/fredchan23/vma-service/actions/workflows/faults-matrix.yml/badge.svg)](https://github.com/fredchan23/vma-service/actions/workflows/faults-matrix.yml)

A small two-service system (analytics service and event store on PostgreSQL) that detects motion in
uploaded video clips. It exists as the **system under test** for a functional-QA portfolio: the test
layer is the point.

## Start here

| Look at | Link |
| --- | --- |
| Latest test report (grouped by requirement ID), coverage, fault and UI reports | [Reports on GitHub Pages](https://fredchan23.github.io/vma-service/) |
| Root-cause analysis of the container-kill tests | [`docs/rca/RCA-001.md`](docs/rca/RCA-001.md) |
| Found vs planted defects | [`docs/faults.md`](docs/faults.md) |
| Performance numbers | [`docs/perf/results.md`](docs/perf/results.md) |
| Requirements and error table | [`docs/spec/SPEC.md`](docs/spec/SPEC.md) |
| Ground-truth tiers per clip | [`docs/ground-truth-tiers.md`](docs/ground-truth-tiers.md) |

**Found vs planted: 8 of 8 planted defects caught** by the suite. One was missed on the first run and
the gap was closed with a new test; the catalogue explains it and the limits of a score from 8 faults.
The green Faults matrix badge means every flag is caught on the latest run.

## How the tests know the right answer

Test clips are generated, not filmed, so the correct events are known before the detector runs.
`tests/data/expected.json` comes from an independent oracle; the detector is then measured against it.

| Tier | Clips | What tests assert |
| --- | ---: | --- |
| exact | 13 | Lossless clips that match the oracle at every sensitivity: frames and timestamps with zero tolerance |
| tolerant | 25 | Lossy clips (or lossless ones slightly off): every boundary within 2 frames |
| failing | 0 | Not usable as ground truth |

Measured against the committed clips; CI re-measures them and fails if the table would change.

## Test layers

| Layer | Where | Run |
| --- | --- | --- |
| Unit and white-box (detector, video reader; line and branch coverage) | `tests/unit` | `bash scripts/test.sh unit` |
| Black-box API, error table, boundaries, concurrency | `tests/api` | `bash scripts/test.sh fast` |
| SQL validation (three-way event check, role privileges, no partial events) | `tests/sql` | `bash scripts/test.sh fast` |
| Fault injection (kill the event store, kill Postgres, restart mid-job) | `tests/fault` | `bash scripts/test.sh fault` |
| UI: upload page, progress bar and results page in a real browser | `tests/ui` | `bash scripts/test.sh ui` |
| Planted faults, one flag at a time | `scripts/faults-matrix.sh` | `bash scripts/faults-matrix.sh` |
| Performance (Locust, published, never gates CI) | `tests/perf` | `bash scripts/perf.sh` |

Every test carries a requirement ID (`@pytest.mark.req("REQ-XXX-NN")`); collection fails on a missing or
unknown ID.

The UI tests use **Playwright** (Python), not Selenium. It covers the same job, and its auto-waiting
removes most sleeps, which keeps the tests stable.

## Run it

Needs Docker, Python 3.13 and Git Bash (Windows) or any Bash. From the repo root:

```
bash scripts/setup.sh              # test venv and dependencies (once)
bash scripts/up.sh                 # build and start the stack; waits until healthy
bash scripts/test.sh fast          # unit, API and SQL tests, reports in reports/
bash scripts/test.sh fault         # fault-injection tests
python -m playwright install chromium   # once, for the UI tests (use the venv's python)
bash scripts/test.sh ui            # UI tests
bash scripts/down.sh               # stop and remove volumes
```

`make -C sut up | down | logs | healthcheck | test` wraps the same scripts. `bash scripts/logs.sh
[service]` shows service logs. Lint: `ruff check . && ruff format --check .`.

The services run on `127.0.0.1`: analytics on 8000 (API docs at `/docs`), event store on 8001, Postgres on
5432. To use it by hand, see [`sut/README.md`](sut/README.md).

## Status and limits

Slices 0 to 7 are built. Planted faults are off by default (`FAULTS` empty). Not yet verified on GitHub:
the `perf.yml` workflow and the new `ui` CI job, until they have run there. Known gaps are listed in the
spec's open questions and in the RCA.

Plan and tasks: [`tasks/plan.md`](tasks/plan.md), [`tasks/todo.md`](tasks/todo.md).
