# ADR-0011: The control panel — a write surface that manages, not executes

- Status: **Accepted**
- Date: 2026-07-18
- Builds on: ADR-0007 (execution model), ADR-0009 (the read-only viewer)

## Context

The v1 viewer is read-only (ADR-0009): every endpoint is a pure read, which is why
it needs no auth, no CSRF, and no confirmation flow. The next surface — the
**control panel** — adds write actions the user asked for: add videos from the UI,
put work on the queues, watch the queue and block/circuit status, and review and
freeze taxonomy proposals. "Nobody wants to run this from the terminal."

The load-bearing question is *what a button does*. Workers are `--once` processes
(ADR-0007); the web server is a different process. A request that ran a worker
inline would block for minutes, pull the LLM and the network into the web process,
and break the thin-façade rule. A request that spawned a worker subprocess would
put long-running, money- and block-risking work under the web server.

## Decision — the panel manages the queue and observes; it does not execute

Every control-panel action is a **thin, fast mutation** to the database — enqueue
a job, reset a deferred/failed job to due, ingest videos, record a taxonomy
decision — mapped to the existing `services`/`storage` operations. The panel never
runs a transcript fetch, an oEmbed call, or an LLM call inside a request.

Execution stays where ADR-0007 put it: `--once` workers, run by a **cron/systemd
timer** (or the CLI). The "no terminal" goal is met by the *timer* draining the
queues on a schedule, not by the web process spawning work. So "trigger a worker"
in the UI means **make the work ready** (enqueue, or clear a block by moving
`retry_at` to now); the panel then shows the queue draining as the timer runs.

This keeps the web process a thin façade with no long-running work, no daemon to
supervise, and the same restartable, idempotent queue the rest of the engine uses.
The cost is honest: a button does not produce an instant result; it schedules one,
and the dashboard reflects progress. That is the correct trade for a personal tool
that must not turn its web server into a job runner.

## Decision — htmx, no authored JavaScript (extends ADR-0009)

The write surface is forms (`hx-post`) and live status fragments
(`hx-trigger="every 3s"` polling a queue partial). This is exactly what htmx does
well, so the control panel keeps the ADR-0009 boundary: server-rendered HTML,
vendored htmx, **no authored JS**. The same core operations serialize as JSON (the
API surface, and the shape MCP will mirror) and as HTML. An authored-JS SPA is
still not justified; if a future need (e.g., drag-to-reorder taxonomy editing)
proves it, that earns its own ADR on evidence.

## Decision — localhost trust, confirmation for costly or irreversible actions

The server stays bound to `127.0.0.1`; there is no auth, because loopback is the
trust boundary (same as v1). But writes are not all equal:

- **Cheap and reversible** (ingest, enqueue a re-run): submit directly.
- **Costly or block-risking** (backfill/enqueue a large batch, reset a block):
  a confirmation step, so a stray click cannot spend money or walk into a ban.
- A minimal same-origin guard (reject a write whose `Origin`/`Host` is not
  loopback) is enough here; full CSRF/auth is deferred with the public surface.

## Decision — the taxonomy freeze stays a deliberate, human, multi-step action

Reviewing proposals and freezing v1 is the governance gate (ADR-0008,
`taxonomy.md` §4). The panel *presents* the proposal batch (name, occurrence and
distinct-video counts, similar existing nodes) and lets a human **merge, reject,
or accept**. Writing `taxonomy_nodes` — the freeze — is an explicit, confirmed
step that names the version it creates; it is **never** one click and **never**
automatic. Because `taxonomy_version` is part of the artifact cache key, the freeze
does not rewrite existing artifacts; the next enrichment run earns fresh ones.

## Consequences

- New write endpoints are `POST`s mapping to `services`/`storage`, plus read
  endpoints for queue/block status. No query or rule logic in the route handlers
  (ADR-0006/0007).
- The control panel is a distinct set of views (e.g. under `/admin`) from the
  public read viewer, so the read surface stays trivially safe to expose later.
- A cron/systemd unit that runs the `--once` workers is part of making the panel
  feel live; documenting/shipping it is a follow-on to this surface.
- Delivery is milestoned: **operate + observe** first (ingest, enqueue/reset,
  queue/block dashboard), **taxonomy review + freeze** second, because the freeze
  carries governance weight and deserves its own care.

## References

- ADR-0007 (`--once` workers; cron/systemd/RSS are callers)
- ADR-0009 (the read-only viewer and the htmx boundary)
- ADR-0008 / `taxonomy.md` §4 (proposals and the freeze gate)
- `docs/ui.md` (the v2 control-panel spec)
