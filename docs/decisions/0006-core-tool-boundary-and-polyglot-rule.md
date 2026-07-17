# ADR-0006: Core/tool boundary and the polyglot rule

- Status: **Accepted**
- Date: 2026-07-16

## Context

Two questions kept resurfacing and blocking design work:

1. Which parts of `video-library` are "the engine", and which are replaceable?
2. Which language should the engine be written in, given that different
   ecosystems offer different strengths (Python for LLM/structured output,
   JS for browser extensions, Go for concurrency and static binaries)?

The second question cannot be answered before the first. "Which language" is
undecidable until "which component" has a boundary.

## Decision — what the core is

**The core is where invariants and state live, not where the most work
happens.**

The test applied: *what changed this week, and what did not?* Acquisition
strategy changed three times in a single week (yt-dlp-first, then browser
capture, then `youtube-transcript-api` primary with `client=tv`). The provider
changed. The pacing changed. None of it moved the taxonomy contract, the
provenance requirement, or the idempotency rule by a single line.

Anything that changes weekly is not the core.

| Component | Classification | Rationale |
|---|---|---|
| Scrape/acquisition tool | **tool** | Video ID in, segments out. Swapped 3× in one week. |
| LLM interpretation | **tool** | A provider, like YouTube is a provider. Stateless; called through a contract (prompt + schema in, structured JSON out). Model/prompt/vendor all change. |
| Taxonomy mechanism | **core** | Holds the invariant: the LLM may select existing taxonomy IDs only; non-matching output becomes a proposal. |
| Provenance | **core** | Invariant: every artifact stores model, prompt/schema version, input hash, taxonomy version. |
| Idempotency / state | **core** | Invariant: existing transcripts are skipped by hash; PostgreSQL constraints are the source of truth. |

The LLM is explicitly **not** core. The core is the part that *distrusts* the
LLM — the code that enforces the taxonomy contract against untrusted model
output. The model is a vendor; the rule-enforcer is the core.

Consequence: the core is small (order of hundreds of lines). Everything else
is logistics in service of classification.

## Decision — the polyglot rule

> **Polyglot is free exactly where the boundary carries no core knowledge.**

The cost of a language boundary is not syntax. It is the seam: a serialization
contract, a second dependency tree, a second runtime version, a second test
setup, and stack traces that cannot cross the boundary. That cost is near-zero
at a process boundary with a stable contract, and severe inside the core.

The project is already polyglot at zero cost: `yt-dlp` is invoked as a
subprocess. That it happens to be written in Python is irrelevant to us — it
does not know our schema, never touches PostgreSQL, and has no concept of a
taxonomy. Video ID in, subtitle file out.

| Boundary | Core knowledge carried | Language |
|---|---|---|
| `yt-dlp` | none | irrelevant (subprocess + CLI contract) |
| `youtube-transcript-api` | none | Python (library, incidental) |
| Browser companion | `video_id` + timestamped segments | **JS** — mandatory; extensions have no alternative |
| Proxy-backed acquisition worker | `video_id` → segments | **Go permitted** if scale justifies it |
| Cron/daemon helper | schema + idempotency + taxonomy version | **Python, non-negotiable** |
| Core | all of it | **Python** |

The cron/daemon row is the counter-intuitive one and the reason this rule is
written down. A scheduler's real job is "what is new?", which is a diff against
existing state — i.e. **idempotency**, i.e. core. Implementing it in a second
language would split one invariant across two implementations, which drift.
That is the actual wound polyglot inflicts, and it is why "each tool in its
best language" cannot be applied blindly.

## Decision — language of the core: Python

Python is chosen for the core on the strength of the taxonomy/enrichment stage,
not the acquisition stage:

- schema-enforced structured output (Pydantic), provider-independent LLM access,
  pgvector clients — the ecosystem for the differentiating layer is Python-first;
- `youtube-transcript-api` is Python, narrow, MIT and maintained;
- the concurrency we actually need is I/O-bound waiting, which `asyncio` covers
  by orders of magnitude (see below).

## Go: deferred, not eliminated

Go was evaluated seriously and has no *current* claim. The reasoning:

- **Runtime speed is irrelevant.** Wall-clock per video is ~1.6 s network plus
  a deliberate ~6 s pace. Interpreter overhead is ~0 ms. A rewrite would change
  a 3-minute job into a 3-minute job.
- **Concurrency against YouTube is capped by policy, not by language.**
  `docs/acquisition-and-scale-strategy.md` §7 caps origin concurrency at 1
  (100 videos) and at most a measured 3 (1,000 videos). Concurrency here is the
  thing that got us blocked, not a capability we want.
- **The scale scenario does not rescue it.** 50 concurrent workers at one
  request per 6 s is ~8 requests/second. `asyncio` handles that at a fraction
  of a percent of its capacity. CPU work per video is a ~500 KB JSON parse.
- **"50 engines" means 50 processes.** IP isolation forces the unit of
  parallelism to be the process. Go's goroutine advantage exists *inside* one
  process; with process-level isolation, 50 Python processes and 50 Go
  processes behave identically.

The one scenario that would give Go a real claim: a distributed acquisition
fleet behind a proxy pool, i.e. the client-scale branch in
`docs/acquisition-and-scale-strategy.md` §6b. If that day comes, the worker is
written in Go, shipped as a static binary, and **the core is not touched** —
because the boundary above carries no core knowledge.

This is the payoff of the boundary rule: deferring the Go decision costs
nothing, while making it now costs real money.

## Consequences

- The core stays a single language (Python) and stays small.
- New tools may be written in any language provided their boundary carries no
  core knowledge; this must be argued in an ADR, not assumed.
- No component may reimplement idempotency, provenance, or taxonomy rules
  outside the core, in any language.
- ADR-0005's "build" framing is superseded by the integrate-first stance: buy
  or adopt tools, write only the core.

## References

- `docs/acquisition-and-scale-strategy.md` §4, §6b, §7 (concurrency caps, scale tiers)
- ADR-0005 (integrate-first stance)
- ADR-0007 (execution model and interface surface)
