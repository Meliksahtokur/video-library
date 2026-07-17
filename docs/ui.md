# UI — read-only library viewer (v1)

Status: proposed. Resolves the V1-UI question (`D-003`) for the read phase; the
control panel (write actions) is deferred to a v2 section below.

## Why this, not a file manager

The library is not files. Each item is a structured record in PostgreSQL: a video
with a transcript, a single structured summary, timestamped sections, and
classifications across five taxonomy axes. A filesystem-style file manager would
flatten that structure and lose exactly what makes the library useful. The v1 UI is
therefore a **read-only library browser** — file-manager-like navigation
(list → open → search → filter), but over the database, built by us.

## Scope

**In:** browse, search and filter the library; open one video to read its summary,
timestamped sections and taxonomy; see provenance. Read-only — the UI issues no
mutations.

**Out (v2, see below):** triggering sync/fetch/enrich, job-queue and block status,
taxonomy freeze/review, auth, multi-user, pagination beyond a simple cursor,
embedding search. FTS is the v1 search baseline (`research/…` found FTS sufficient
at this scale; pgvector is a later call).

## Architecture (ADR-0006, ADR-0007)

- **Thin HTTP façade (FastAPI).** The *same* core read functions the CLI uses,
  serialized two ways (ADR-0009): as JSON for the HTTP API surface ADR-0007 plans
  and MCP will mirror, and as server-rendered HTML for the browser. No business
  logic in the façade — it maps requests to core reads and renders.
- **Server-rendered HTML + htmx** (ADR-0009), served by the façade. htmx drives
  interactivity (open a card, live search/filter) via HTML attributes; we author
  no JavaScript. The front-end is a presentation boundary only — no schema,
  idempotency or taxonomy knowledge leaves Python (ADR-0006 polyglot rule).
- **Localhost only.** Bind `127.0.0.1`. No auth in v1 (local trust). Never `0.0.0.0`.
- **Data boundary.** The viewer serves the user's private captured content to the
  local browser only. The UI *code* ships in the public repo (portfolio); the
  *content* never does. No transcripts/summaries/IDs enter the repo.

## Read model

Source of truth is the `summary` artifact (`artifacts.output`, jsonb) joined to
`videos`. Fields available today: `summary_short`, `summary_detailed`,
`sections[{start_ms, end_ms, gist, topics}]`, `topics`, and the five axes
(`topic`, `content_type`, `level`, `purpose`, `language`), plus `keywords`,
`entities`. Provenance: `model`, `prompt_version`, `taxonomy_version`.

Note: `videos.title` is currently empty (titles are not fetched). The UI uses
`summary_short` as the card label until titles are populated — a separate task, not
a UI blocker.

## HTTP endpoints (read-only JSON)

- `GET /api/stats` → library counts (videos, transcripts, summaries, pending jobs)
  for the header.
- `GET /api/videos?q=&facet=&value=&cursor=` → list of cards: `{video_id,
  label, summary_short, topics[], language, state}`. `q` is FTS over
  `summary_short`/`summary_detailed`; `facet`/`value` filter by an axis value.
- `GET /api/videos/{video_id}` → full detail: both summaries, `sections` with
  timestamps and per-section topics, all five axes, keywords, entities, and a
  provenance block.
- `GET /api/facets` → axis values with counts, for the filter controls. Until
  taxonomy v1 is frozen this reads from `taxonomy_proposals` (topic axis); after
  the freeze it reads `taxonomy_nodes`. The endpoint shape does not change.

Every endpoint is pure read. IDs in responses are the internal `video_id`; the
YouTube id is included only in the detail view (for an "open at timestamp" link),
served to the local browser, never logged or committed.

## Front-end views

- **Library:** search box + facet dropdown + a grid of video cards (label, short
  summary, topic chips). Filtering and search re-query the API; no full reload.
- **Detail:** short + detailed summary; a sections list where each row shows its
  timestamp range and gist, with an optional "open at mm:ss on YouTube" link;
  topics and axis values as chips; a small provenance footer (model, prompt
  version).

## Stack

- Backend: **FastAPI + uvicorn + Jinja2**, bound to `127.0.0.1`. Typed, gives the
  JSON surface ADR-0007 wants and a natural place for MCP parity later.
- Front-end: **htmx + server-rendered HTML/CSS** (ADR-0009), no build step and no
  authored JS. An authored-JS SPA is deferred until the v2 control panel proves it
  is needed.
- Same-origin (façade serves both HTML and JSON), so no CORS needed.

## Testing

Endpoint tests with FastAPI's `TestClient` against `VIDEO_LIBRARY_TEST_DSN`, same
pattern and skip-when-unset behavior as the existing suite. Assert shape, filtering,
FTS, and that no endpoint performs a write.

## Milestones

1. **M1 — JSON read API:** `/api/stats`, `/api/videos`, `/api/videos/{id}`,
   `/api/facets`, with tests. This alone replaces the SQL-to-read-summaries workflow.
2. **M2 — minimal UI:** server-rendered library grid + detail view (htmx), on localhost.
3. **M3 — search + facet filter** wired to the API.

## v2 — control panel (deferred)

A later phase adds write actions over the same façade: trigger `sync`/fetch/enrich,
show job-queue and block status, and review/freeze taxonomy proposals. These are
mutations and get their own care (confirmation, the taxonomy-freeze governance gate
stays a deliberate human action). Not in v1.
