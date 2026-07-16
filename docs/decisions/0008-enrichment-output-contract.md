# ADR-0008: The enrichment output contract

- Status: **Accepted**
- Date: 2026-07-17

## Context

Three questions had to be settled before the first LLM call:

1. Does one video's reading produce one artifact, or several passes?
2. Do we chunk, and if so, what do we chunk?
3. Where does the summary's evidence live?

They looked separate. They are the same question: **what does the model produce
while it has the transcript in front of it?**

## Decision — one call per video

The model reads the transcript once and returns summary, sections, tags and topic
candidates in a single structured call.

The alternative — chunk in one pass, summarize in another — was rejected for two
reasons:

- **It costs context twice for a worse answer.** A 30-minute transcript is around
  8–9k tokens; it fits. Map/reduce exists for documents that do not fit, and
  `architecture.md` §6 already limits chunking to that case. Splitting a
  transcript that fits means the model loses the links between distant paragraphs
  — which is exactly what a summary is for.
- **A publisher explains several things at once.** One stretch can be about
  agentic orchestration *and* pipeline wiring. The topic axis is multi-label and
  `video_taxonomy` is many-to-many precisely so this does not have to be forced
  into one label.

## Decision — sections are an extraction, not a partition

`sections` is an array of `{start_ms, end_ms, gist, topics}`. It marks the
stretches that carry substance and **nothing else**.

This distinction is the point:

- **Chunking** partitions: every millisecond lands somewhere. The five minutes
  where the speaker talks about the apple he ate become a chunk, get embedded,
  and match a future search for "food".
- **Extraction** selects: filler, sponsor reads, intros and tangents get no
  section at all. They are not indexed because they are not content.

**Coverage below 100% is the feature, not a defect.** Measured on the first real
run: a 30.5-minute video produced 25.6 minutes of sections across 9 stretches,
and the first section began at 02:08 — the intro was dropped on its own.

Note that this is a different measurement from `transcripts.coverage_ratio`,
which guards against a *truncated transcript* and is expected to be ~1.0. Section
coverage is expected to be below 1.0. Confusing the two would turn a working
extraction into a false alarm.

## Decision — the raw transcript is never chunked

`transcripts.segments` keeps the full, timestamped, unsplit transcript. It is
never partitioned, and it serves a different job from the sections:

| | Job | Why |
|---|---|---|
| `transcripts` (raw, whole) | Postgres full-text search | Exact term recall. The summary may not mention "pgvector"; the transcript does. |
| `artifacts.output.sections` (extracted) | future semantic retrieval | Dense, filler-free, anchored to the video. |

We are not choosing between them. The raw transcript is stored anyway, so
full-text costs nothing extra; what we choose is only what would get *embedded*.

## Decision — sections carry timestamps, and that is why they exist now

The tempting alternative was: produce summaries now, chunk them later if a vector
layer ever happens.

That loses the anchor. A summary chunked after the fact has no timestamps, so
FR-009 — return to the moment in the source — dies with it. Recovering the
anchors would need a second LLM pass over every video.

Because the model is reading anyway, emitting boundaries costs almost nothing
now. So:

- the vector layer can be built later with **no further LLM spend** — the chunks
  are already stored and already anchored;
- this commits no infrastructure and does not pre-empt `D-007`. There is no
  pgvector, no `chunks` table, no embedding. It is richer JSON inside
  `artifacts.output`, and ignoring it costs nothing.

## Decision — topics are candidates, never nodes

Enrichment writes **no** `taxonomy_nodes` row. Topic strings become
`taxonomy_proposals`, merged by normalized name.

The reason is not distrust of the model in general — it is that **one video is
not enough evidence to open a category**. Reading a single video, the model
cannot know whether a distinction matters across the library; it can only guess.
Given 30 accumulated proposals plus the existing nodes, that same question
becomes answerable.

The first real run demonstrated the failure mode immediately. One video produced
15 topics including `cmux`, `cmux versus tmux` and `Terminal multiplexing` —
three names circling one concept — and `Multi-agent orchestration`,
`Three-tier agent orchestration` and `Event-driven orchestration`. Had each been
allowed to create a node, the library would have fragmented on its first video.

`taxonomy.md` §4 already anticipates the resolution: a batch review by a human
**or a stronger model**. So the LLM may indeed build the taxonomy — at batch
level, where the evidence to do it well exists. What it may not do is build it
one video at a time.

## Consequences

- The bootstrap pass runs with `taxonomy_version = "none"`: there are no nodes to
  select from yet, so it proposes instead of assigning. Because
  `taxonomy_version` is part of the artifact cache key, freezing `v1` later earns
  a fresh artifact automatically — no invalidation logic.
- After `v1` is frozen, summary and classification come from **one** call per
  video, as `SPEC.md` §6 requires. The two-pass shape is a bootstrap cost paid
  once, and it buys a taxonomy derived from real content rather than guessed
  before reading any.
- The application validates what the schema cannot: section timestamps must fall
  inside the transcript. A citation pointing outside the video is a
  hallucination, and failing the artifact is better than storing evidence that
  leads nowhere.
- Topic hierarchy is deferred, not designed away: `taxonomy_nodes.parent_id` is
  nullable, so `v1` can start flat and grow parents later without a migration.

## References

- ADR-0006 (the LLM is a tool; the core is the part that distrusts it)
- `docs/taxonomy.md` §0 (two-layer classification), §4 (the proposal queue)
- `SPEC.md` §6 (one structured call), FR-005/FR-006/FR-007/FR-009
