# ADR-0003: Lightweight polling and a Postgres job table

- Status: Accepted
- Date: 2026-07-16

## Decision

The MVP consists of `sync-playlists --once` and `worker --once` commands, a
single Postgres, and one or two systemd timer/cron invocations per day. No Redis,
Celery, Kafka, Temporal, or bespoke daemon is added.

## Rationale

At the expected personal-library scale, correctness matters more than queue
throughput. Postgres unique constraints plus lease and retry columns give both
idempotency and operator visibility. A heavier runtime is reconsidered only if a
measured backlog or latency requirement appears.
