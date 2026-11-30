# Video Motion Analytics: SUT and Test Portfolio

[![CI](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml/badge.svg)](https://github.com/fredchan23/vma-service/actions/workflows/ci.yml)
[Latest test report](https://fredchan23.github.io/vma-service/)

A small two-service system (analytics service and event store on PostgreSQL) that detects motion in uploaded video clips, built as the system under test for a functional-QA portfolio. The test layer is the point: ground-truth clips, white-box, black-box, SQL, fault-injection, performance, UI and CI.

Status: work in progress (slice 2 done: ground-truth clips, detector, happy-path API and SQL tests).

- Spec: [`docs/spec/SPEC.md`](docs/spec/SPEC.md)
- Plan and tasks: [`tasks/plan.md`](tasks/plan.md), [`tasks/todo.md`](tasks/todo.md)

Root-cause analysis and full run instructions are added in later slices.
