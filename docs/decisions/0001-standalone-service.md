# ADR-0001: Standalone small service

- Status: Accepted
- Date: 2026-07-16

## Context

Video ingestion, transcript acquisition and a personal knowledge library have a
different lifecycle, data model and operational risk profile than the `is-motoru`
listing pipeline and the `tools-bank` multi-agent control plane.

## Decision

The system becomes an independent repository and deploy unit under
`/home/melik/video-library`. Patterns from `is-motoru` may be reimplemented; its
code is never imported at runtime. `tools-bank` stays confined to
development/review orchestration.

## Consequences

- Boundaries and the dependency graph stay simple.
- Transcript-provider experiments cannot affect another system's runtime.
- A small amount of protocol/idempotency thinking is reimplemented rather than
  shared.
- A separate migration, deploy and observability surface is required.
