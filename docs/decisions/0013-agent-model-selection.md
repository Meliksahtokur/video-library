# ADR-0013: Agent and model selection

- Status: **Accepted**
- Date: 2026-07-19
- Builds on: ADR-0011, ADR-0012

## Decision

The worker has one global persisted agent, model, and reasoning-effort selection.
`app_settings` stores the desired selection; the systemd unit remains generic. A
registry discovers local agent CLIs with `which`, so a future per-job policy only
needs to call the same factory for each job.

The control panel saves cheaply and never restarts a worker or invokes an LLM. On
daemon startup the resolved, post-fallback selection is echoed as `llm.active.*`.
The panel compares it with the saved selection and shows pending restart.

Explicit CLI flags override saved values, which override adapter defaults. Invalid
or undiscovered selections warn and fall back rather than causing systemd restart
loops; only having no available agent CLI is fatal. Migration `0008` owns the
settings table.
