# Video Motion Analytics: SUT and Test Portfolio

[![CI](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml/badge.svg)](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml)
[![Faults matrix](https://github.com/fredchan23/vma-service/actions/workflows/faults-matrix.yml/badge.svg)](https://github.com/fredchan23/vma-service/actions/workflows/faults-matrix.yml)
[Latest test report](https://fredchan23.github.io/vma-service/)

A small two-service system (analytics service and event store on PostgreSQL) that detects motion in uploaded video clips, built as the system under test for a functional-QA portfolio. The test layer is the point: ground-truth clips, white-box, black-box, SQL, fault-injection, performance, UI and CI.

Status: work in progress (slices 0 to 5 done: ground-truth clips, detector, API and SQL tests, fault injection, planted faults).

**Found vs planted: 8 of 8 planted defects caught** by the fast suite ([catalogue](docs/faults.md); the green Faults matrix badge means every flag is caught on the latest run).

- Spec: [`docs/spec/SPEC.md`](docs/spec/SPEC.md)
- Root-cause analysis of the container-kill tests: [`docs/rca/RCA-001.md`](docs/rca/RCA-001.md)
- Plan and tasks: [`tasks/plan.md`](tasks/plan.md), [`tasks/todo.md`](tasks/todo.md)

Full run instructions are added in a later slice.
