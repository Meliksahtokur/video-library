# ADR-0009: The read-only viewer and its front-end boundary

- Status: **Accepted**
- Date: 2026-07-18

## Context

The V1-UI question (`D-003`) is being resolved. The first UI is a **read-only
library viewer**: browse, search and filter the library, and open one video to read
its summary, timestamped sections and taxonomy. Write actions — triggering
sync/fetch/enrich, reviewing and freezing taxonomy — are deferred to a later control
panel (see `docs/ui.md`).

ADR-0006 requires an ADR to justify any new language boundary. A browser front-end is
a candidate boundary, and there are two shapes for it:

1. An authored-JavaScript single-page app consuming a JSON API.
2. Server-rendered HTML with htmx for progressive interactivity.

The browser companion in ADR-0004 was already accepted as JS, but that is a different
component. The viewer needs its own decision, and the goal is the **thinnest boundary
that meets a read-only need** — not the most capable front-end we could build.

## Decision — the v1 UI is read-only

The viewer issues no mutations. This resolves `D-003` for the read phase and keeps the
first surface simple: every endpoint is a pure read, so there is no auth, no CSRF, no
confirmation flow to design yet. The taxonomy-freeze governance gate and other write
actions stay a deliberate later step, each with its own care.

## Decision — server-rendered HTML with htmx, not an authored-JS SPA

The façade renders HTML with Jinja2 and uses **htmx** for the interactive parts —
clicking a card to open a detail view, live search and facet filtering without a full
reload. htmx is a vendored library driven by HTML attributes; **we author no
JavaScript**.

The authored-JS SPA was rejected for v1:

- **Read-only browsing has no client-side state to manage.** A grid, a detail view
  and a search box are exactly what server-rendered HTML plus htmx does well. An SPA
  would add client state, a JSON-client layer and a build toolchain for interactivity
  the viewer does not need.
- **It keeps the boundary minimal.** The point of asking the ADR-0006 question is to
  avoid a language boundary that carries weight. htmx markup is barely more than HTML;
  there is no authored-JS logic to drift from the core.

If the v2 control panel proves it needs rich client-side interaction, an authored-JS
boundary can be argued **then**, in its own ADR, on evidence. We do not pre-commit to
it now.

## Decision — one operation set, two serializations

The FastAPI façade exposes the **same core read operations** two ways: as JSON (the
HTTP API surface ADR-0007 plans, and the shape MCP will mirror) and as server-rendered
HTML for the human. Rendering — to JSON or to HTML — is presentation, not business
logic, so both live in the façade without violating ADR-0007's thinness rule. The core
read functions remain the single source; neither serialization owns any decision.

This satisfies the ADR-0006 polyglot rule directly: the front-end boundary carries **no
core knowledge**. No schema, idempotency or taxonomy rule leaves Python; templates and
htmx attributes only present what the core already computed.

## Consequences

- Runtime dependencies added: FastAPI, uvicorn, Jinja2, and a vendored htmx asset.
  uvicorn is accepted (user, 2026-07-18).
- The server binds `127.0.0.1` only and serves the user's private content to the local
  browser; the UI *code* ships in the public repo, the *content* never does.
- When the control panel arrives, revisit whether an authored-JS boundary is then
  justified — as a new ADR, not as a silent addition.
