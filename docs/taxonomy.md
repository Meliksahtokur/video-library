# Taxonomy and the LLM Contract

## 0. Two-layer classification

Classification is two separate layers, and they are never conflated:

1. **The publisher layer (deterministic, no LLM):** channel/publisher information
   comes from the video metadata (the channel identity in the `videos` table).
   The library can always be filtered by publisher; this layer needs no LLM call,
   no taxonomy node and no governance, and it costs nothing.
2. **The content layer (LLM, controlled):** the axes below plus open-ended
   entities/keywords. Only this layer is LLM output, and only it is subject to the
   allowlist/proposal rules.

A single query can combine both layers: "advanced videos on `AI > Agents` from
channel X".

## 1. Axes (the content layer)

The taxonomy is not squeezed into one category field. Each video is classified on
these independent axes:

| Axis | Kind | First examples |
|---|---|---|
| Topic tree | hierarchical, multi-label | `AI > Agents > Orchestration` |
| Content type | controlled enum | tutorial, talk, review, news, research |
| Level | controlled enum | beginner, intermediate, advanced |
| Purpose | controlled multi-label | learning, application, reference, decision-making |
| Language | controlled code | a BCP-47/ISO-based language code |
| Entity/keyword | open-ended | people, products, frameworks |

Entities/keywords are not taxonomy nodes. They may be normalized, but no
governance gate opens for each new entity.

### Semantic assignment policy

Topic assignment follows the substantive meaning of the content, not merely the
speaker's chosen label. The raw timestamped transcript and its provenance preserve
what the speaker actually said; normalization never rewrites that evidence.

- A passing product mention is an entity mention, not automatically a topic.
- A section may carry multiple topics when it substantively covers multiple
  concepts. Section topics may be specific and multi-label.
- Video-level topics are a compressed set of roughly 3–5 broad, library-level
  concepts, not a union of every section label.
- When an existing canonical taxonomy ID fits, the model selects that ID. Content
  that does not fit becomes a proposal; the model never silently creates a node.
- Weak evidence does not justify inferring a different meaning. Ambiguous mappings
  remain proposals or require review.

Conceptual scope does not imply storage hierarchy. For example,
`Multi-agent orchestration` is narrower than `Multi-agent systems`, and
`Agentic coding` is narrower than `Agentic engineering`, while flat v1 may keep
all of them as independent nodes. Parent-child relationships are introduced only
through a separate, reviewed taxonomy decision.

## 2. Identity and versioning

- Every `taxonomy_node` carries an immutable ID and a readable slug.
- Changing a parent or renaming does not break the ID.
- Every enrichment artifact stores the `taxonomy_version` it used.
- Nodes are never deleted; they are retired with `active=false` and, where
  appropriate, `replaced_by_id`.
- The LLM prompt receives only active IDs, names, short descriptions and the
  parent path where needed.

## 3. The LLM rule

The LLM may only choose from the existing category IDs it was given. A free-text
category is not accepted. If the content matches no node, it does not create one;
it emits `taxonomy_proposals`.

A simplified example output:

```json
{
  "summary_short": "...",
  "summary_detailed": "...",
  "topic_node_ids": ["topic_ai_agents_orchestration"],
  "content_type_id": "content_tutorial",
  "level_id": "level_intermediate",
  "purpose_ids": ["purpose_learning", "purpose_application"],
  "language": "tr",
  "entities": [
    {"kind": "framework", "name": "LangGraph"}
  ],
  "keywords": ["multi-agent", "durable execution"],
  "taxonomy_proposals": [],
  "evidence": [
    {"start_ms": 92000, "end_ms": 118000, "claim": "..."}
  ]
}
```

The application validates the following deterministically:

- are all IDs in the allowlist that was sent;
- do the single-valued axes have exactly one selection;
- are the timestamps within the transcript's range;
- are the enum, length and count limits satisfied;
- is the proposal merely a spelling variant of an existing node.

Invalid output gets at most one repair call; there is no unbounded LLM retry.

## 4. The proposal queue

A proposal carries at least:

- the proposed name and parent ID;
- a short scope definition;
- the video ID and timestamp evidence;
- the model/prompt/taxonomy version;
- similar existing node IDs;
- an occurrence count and the number of distinct videos;
- a state: `pending | accepted | merged | rejected`.

Proposals with the same normalized name and parent are merged. Once 20–30 strong
proposals accumulate, a human or a stronger model reviews them in a batch. A
single video can never open a new category.

## 5. V1 bootstrap

1. Pick 30–50 representative videos across different playlists and content types.
2. Fetch the transcripts and produce the standard summary artifacts.
3. Have a strong model propose a hierarchy from those samples only.
4. A human fixes node scopes, over-fine branches and overlapping axes.
5. Assign IDs, create test fixtures and freeze as `taxonomy_version=v1`.
6. Make later changes through proposal batches and versioned migrations.

V1's goal is not a flawless ontology; it is stable filtering and low model
freedom.
