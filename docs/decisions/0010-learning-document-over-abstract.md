# ADR-0010: The enrichment artifact is a learning document, not an abstract

- Status: **Accepted**
- Date: 2026-07-18
- Amends: ADR-0008 (the enrichment output contract)

## Context

ADR-0008 settled the *shape* of the enrichment call — one structured call per
video, sections as an extraction, topics as candidates. It left the *summary*
field defined as `summary_short` (one or two sentences) plus `summary_detailed`
("a few paragraphs covering the substance").

The first real run exposed that this deliverable is the wrong product. Measured on
a 30–40 minute talk, `summary_detailed` came out at roughly two thousand
characters — a promotional overview that compresses the video away. The library's
purpose is a **learning set**: the reader should be able to absorb what a video
teaches — the ideas, the connections between them, the technologies named, and the
practical know-how — from the record alone. An abstract classifies a video; it does
not let you learn from it. Small output token spend was the visible symptom of the
same defect.

The framing "summary" was itself the mistake. The goal is structured learning-set
data, not a shorter version of the video.

## Decision — replace the abstract with an open-ended learning document

The enrichment output adds `learning_document`: a deep, faithful, structured
Markdown document that compiles everything the video teaches, organized with
headings that follow the video's own flow. It preserves specifics (names,
versions, numbers, cause-and-effect) rather than generalizing them away.

- **Length is open-ended and set by the content.** The model writes as much as the
  material needs and no more. There is no target length; long is expected for rich
  videos. Modern models do not pad, so "no length cap" does not mean "bloat".
- **`summary_short` stays** — it is the card/list label, one or two sentences, and
  a genuine short overview is still useful.
- **`summary_detailed` is retired.** The learning document replaces it. Reads still
  fall back to `summary_detailed` for artifacts produced before this change, until
  they are re-enriched.
- **`title` is added.** `videos.title` is populated by a separate metadata step and
  is often empty; the model produces a human label so records are never nameless.

This does not disturb the rest of ADR-0008. One call per video still holds — the
learning document is produced in the same pass as sections and tags, while the
model has the whole transcript in front of it. Sections remain an extraction with
timestamps (FR-009); topics remain candidates, never nodes.

## Decision — the reader's language is the output language

The learning document, its short overview, the title and each section gist are
written in a single configured output language (`Turkish` today; user, 2026-07-18).
The video's own spoken language is recorded separately in the `language` field.

Topics, entities and keywords stay **canonical English** regardless, because they
are taxonomy keys and must stay mergeable across videos of any language. This keeps
the classification layer language-independent while the human-facing text follows
the reader.

## Consequences

- `PROMPT_VERSION` and `SCHEMA_VERSION` are bumped. Because both are part of the
  artifact cache key, re-enriching earns a **new** artifact row; the previous
  abstract is retained, not overwritten — the DB is its own archive. The viewer
  reads the newest artifact per video (`DISTINCT ON … created_at DESC`), so the
  deeper document appears automatically once produced.
- A per-call LLM timeout ceiling is raised (a long document can take minutes) and
  is configurable via `worker --timeout`.
- The viewer renders `learning_document` as Markdown (a `markdown` runtime
  dependency, rendered server-side; the content is the user's own, served only to
  their local browser).
- The publisher layer (`videos.channel_title`, `title`) is still unpopulated. It is
  a deterministic metadata fetch (`taxonomy.md` §0), tracked separately from this
  content change.

## References

- ADR-0008 (the shape of the enrichment call, which this amends)
- ADR-0009 (the read-only viewer that renders the document)
- `docs/taxonomy.md` §0 (the deterministic publisher layer, still to be populated)
- SPEC.md §6 (one structured call per video)
