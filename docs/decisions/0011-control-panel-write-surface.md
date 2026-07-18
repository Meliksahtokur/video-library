# ADR-0011: The control panel — a write surface with hybrid execution

- Status: **Accepted**
- Date: 2026-07-18
- Builds on: ADR-0007 (execution model), ADR-0009 (the read-only viewer),
  ADR-0012 (the worker daemon and supervision)

## Context

The v1 viewer is read-only (ADR-0009): pure reads, so no auth, no CSRF, no
confirmation. The next surface — the **control panel** — adds the write actions the
user asked for: add videos, put work on the queues, watch the queues and the
block/circuit status *in detail*, and review and freeze taxonomy proposals.
"Nobody wants to run this from the terminal."

The load-bearing question was *what a button does*, given that workers are separate
processes (ADR-0007/0012) and the web server must not become a job runner.

## Decision — hybrid execution: cheap in the request, heavy on the daemon

- **Cheap, safe actions run in the request.** Ingesting videos, enqueuing a
  re-enrich, resetting a blocked queue — these are fast database mutations, so the
  request does them directly and returns the result immediately.
- **Heavy work runs on the daemon, never in the web process.** A transcript fetch,
  an oEmbed call, an LLM call — the panel only *enqueues* these; the worker daemon
  (ADR-0012) executes them. The request never spawns a worker, calls the network,
  or invokes the LLM. So "run enrichment" means "enqueue it"; the daemon picks it up
  and the dashboard shows it move.

This keeps the web process thin and free of long-running, money- and block-risking
work, while still giving instant feedback for the cheap majority of actions.

## Decision — detailed, reliable monitoring from the shared database (+ logs)

The panel observes the daemon through **PostgreSQL**, the shared source of truth the
daemon commits to job-by-job. Two levels, both required:

- **State detail (poll the jobs table every few seconds):** per-job state, queue,
  subject, attempt/max, last error class and summary, `retry_at`, the holding
  worker, batch progress, and the block/circuit indicator. Reliable and smooth
  because it is just reads of committed rows.
- **Liveness (ADR-0012 heartbeat):** a stale/missing heartbeat is shown as "worker
  down/stale," so a crashed or hung worker is never displayed as busy. This also
  distinguishes a genuinely-running long job from a dead one.
- **Graphs and live logs:** throughput, queue depth, success/fail and token spend
  are graphed from the same data; the full logs live in journald (ADR-0012) and are
  streamed to the panel on demand (SSE). The default view is graphed; the raw log is
  one click away — "not everything vomited on screen, but graphed and inspectable."

The honest limit, recorded so no one over-promises: the database shows a long job as
*running with elapsed time*, not a percentage inside a single LLM call. Sub-call
progress would need the worker to emit finer events; it is out of scope here.

## Decision — htmx for the surface, a small JS budget for /admin only

Forms and status fragments stay htmx + server-rendered HTML (ADR-0009). Graphs and
live-log streaming are the rich, real-time interaction ADR-0009 said would justify
authored JS **in its own ADR, on evidence** — and the monitoring requirement is that
evidence. So the **control panel (`/admin`) gets a small, vendored JS budget**: a
charting library and an SSE client. The **public read viewer stays JS-free**;
because `/admin` is a separate surface, the two boundaries do not have to match.

## Decision — localhost trust, confirmation for costly or irreversible actions

The server stays bound to `127.0.0.1`; loopback is the trust boundary, so no auth.
A minimal same-origin guard rejects any write whose `Origin`/`Host` is not loopback.
Cheap, reversible actions submit directly; costly or block-risking ones (a large
backfill, a queue reset) take a confirmation step so a stray click cannot spend
money or walk into a ban.

## Decision — the taxonomy freeze stays a deliberate, human, multi-step action

Reviewing proposals and freezing v1 is the governance gate (ADR-0008,
`taxonomy.md` §4). The panel presents the batch (name, occurrence and distinct-video
counts, similar nodes) and lets a human merge/reject/accept; writing `taxonomy_nodes`
is an explicit, confirmed step naming the version it creates — never one click, never
automatic. The version cache key means the freeze does not rewrite existing
artifacts.

## Consequences

- New `POST` write endpoints map to `services`/`storage`; new read endpoints and an
  SSE endpoint serve the dashboard. No query or rule logic in handlers (ADR-0006/7).
- `/admin` is a distinct surface from the public viewer, with its own (small) JS.
- Delivery is milestoned: **operate + observe** first (the daemon, ingest,
  enqueue/reset, the live queue/block dashboard with graphs and logs), **taxonomy
  review + freeze** second, because the freeze carries governance weight.

## References

- ADR-0012 (the daemon this enqueues to, and its supervision/heartbeat)
- ADR-0009 (the read-only viewer and the htmx boundary this extends)
- ADR-0007 (workers as separate callers); ADR-0008 / `taxonomy.md` §4 (the freeze)
- `docs/ui.md` (the control-panel spec)
