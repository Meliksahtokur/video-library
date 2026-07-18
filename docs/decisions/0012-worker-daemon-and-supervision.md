# ADR-0012: The worker daemon and its supervision

- Status: **Accepted**
- Date: 2026-07-18
- Amends: ADR-0003 (lightweight runtime), ADR-0007 (execution model); the roadmap's
  "no bespoke long-running daemon" line is narrowed, not dropped.

## Context

The control panel (ADR-0011) needs work to *run* — click, and the batch drains
while the user watches — without turning the web server into a job runner. The
original runtime rule avoided a **bespoke scheduler/queue infrastructure**
(Redis/Celery/Kafka/Temporal) and a hand-written supervisor. It was read, too
broadly, as "no long-running process at all."

That reading was reconsidered on the user's challenge: a supervised worker *loop*
is not the heavy thing the rule feared. It is the existing `claim → process →
commit` code inside a `while`, with an idle sleep. The lease + `FOR UPDATE SKIP
LOCKED` + crash-reclaim design was built for exactly this.

## Decision — a long-running worker daemon

`worker --loop` runs the same per-queue processing as `worker --once`, in a loop:
claim the next due job across the queues, process it, commit, and when nothing is
due, sleep with backoff before trying again. It honors everything the `--once`
worker does — pacing, the circuit breaker (`defer_queue` on a block), lease-based
crash recovery — so nothing about correctness changes; only the *shape* of the
caller does. `--once` stays, for cron and for tests.

- **Money is controlled by the queue, not the daemon.** The daemon only processes
  what is *enqueued*. Enqueuing enrichment (which spends tokens) stays a deliberate
  act in the control panel; the daemon never invents work. "What runs" is still a
  human decision — the daemon only decides *when*, within pacing.
- **Idle is cheap.** An empty queue means the daemon sleeps; it does not spin.

## Decision — one supervisor for both processes: systemd, not mutual supervision

The worker daemon and the web server are supervised **independently by systemd**,
the process whose whole job is to stay alive and restart services:

- `Restart=always` (with backoff) on each unit → either is restarted on its own
  when it dies, with no dependence on the other being healthy.
- `WatchdogSec` where a unit pings systemd; a stopped ping is treated as a hang and
  the unit is killed and restarted — this catches freezes, not only crashes.
- `WantedBy=multi-user.target` → both return after a reboot.

**Mutual supervision (each process restarts the other) is explicitly rejected.** It
cannot recover from both dying or from a reboot, it invites split-brain and restart
thrash, it asks a crashing process to reliably perform supervision, and it couples
two processes that are otherwise independent — reinventing an init system, worse.

The two share **PostgreSQL**, not each other. The server down does not stop the
daemon draining the queue; the daemon down does not stop the server showing (and
enqueuing to) the now-stalling queue. They degrade independently — a feature the
mutual-restart idea would have destroyed.

## Decision — a heartbeat makes liveness observable

The daemon writes a periodic heartbeat (a `worker_heartbeats` row: worker id, last
seen, the queue and job it is on). The control panel reads it: a stale or missing
heartbeat is shown as "worker down/stale" — while systemd is already restarting it.
Recovery is systemd's job; *visibility* is the heartbeat's. Together they answer the
real need behind "notice and recover if one dies" without coupling the processes.

## Consequences

- New `worker_heartbeats` table (a migration). The daemon updates it each tick and
  while a long job runs, so "running" is distinguishable from "hung."
- systemd units ship in the repo (`deploy/` or `packaging/`), disabled by default;
  running them is a deliberate local setup step. journald then holds the full logs
  (the control panel's live-log stream reads from there — ADR-0011).
- ADR-0003/0007 still hold in spirit: no bespoke scheduler, no Redis/Celery, no
  hand-written supervisor. A systemd-managed loop is none of those.
- Tests exercise `--loop` through one bounded iteration and the heartbeat/stale
  logic; the long-running behavior itself is not unit-tested (it is a `while` and a
  sleep around already-tested code).

## References

- ADR-0007 (`--once` workers, the execution model this extends)
- ADR-0011 (the control panel that enqueues the work this daemon runs)
- ADR-0003 (the lightweight-runtime rule this narrows)
