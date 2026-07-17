# Minimum Data Model

## Tables

### `playlists`

YouTube playlist identity, title, active flag, last sync cursor/time and source
settings. `source_type` (`playlist | channel | link_list`) distinguishes the
source kind; a channel source is normalized into this table as its uploads
playlist (`UU...`), so there is no separate channel table. Stores no
secrets/cookies.

### `videos`

`youtube_video_id` unique; title, channel, publish time, duration, accessibility
and processing state. The canonical video record, independent of any playlist.

### `playlist_videos`

Many-to-many membership. `(playlist_id, video_id)` unique; carries `position`,
first/last seen times and a `present | removed` state. The history of a removed
membership is preserved.

### `transcripts`

Video, provider, language, manual/generated, segment JSON or normalized child
segments, transcript hash, provider metadata and retrieval time. A semantically
identical transcript must not trigger enrichment again.

### `artifacts`

Stores summaries, classifications and, later, chunk summaries. Mandatory
provenance: `artifact_type`, `input_hash`, `model`, `provider`,
`prompt_version`, `schema_version`, `taxonomy_version`, the output JSON,
token/cost and timestamps.

### `taxonomy_nodes`

Axis, immutable ID, parent, slug, name, description, active flag and version.

### `video_taxonomy`

The video–artifact–node relation, with confidence and evidence timestamps. No
duplicate for the same artifact and node.

### `taxonomy_proposals`

The batch review queue where the LLM leaves what it could not classify, instead
of creating a category directly.

### `jobs`

`job_type`, subject, state, attempt, max attempts, `retry_at`, lease
owner/expiry, input hash, error class and a bounded error summary. The job result
and the state transition close within the same transaction boundary.

### `sync_runs`

A source scan's start/end time; unique identities seen, new to the library,
already present, and memberships removed; the cursor and a classified error
summary. `seen = new + already_present`; removals are reconciled only after a
complete scan.

### Later: `chunks`

Added once full-text/vector search proves its value. Simple search over the
transcript and artifact JSON is enough to begin with.

## Key constraints

```text
videos                  UNIQUE (youtube_video_id)
playlist_videos         UNIQUE (playlist_id, video_id)
transcripts             UNIQUE (video_id, provider, language, transcript_hash)
artifacts               UNIQUE (video_id, artifact_type, input_hash,
                                prompt_version, taxonomy_version)
video_taxonomy          UNIQUE (artifact_id, taxonomy_node_id)
taxonomy_proposals      UNIQUE (taxonomy_version, axis, parent_id,
                                normalized_name)
```

Active-job uniqueness is enforced with a partial index or a separate dedup key.
If multiple workers become necessary, correctness must come from Postgres
constraints and transactions — never from an in-code "does it already exist?"
check.
