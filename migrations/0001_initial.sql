-- Phase 1 initial schema.
--
-- The constraints in this file are the source of truth for idempotency. Nothing
-- in the application layer may re-implement them, and no code path may rely on a
-- query-then-insert check where a constraint can decide instead.

-- ---------------------------------------------------------------------------
-- Sources
-- ---------------------------------------------------------------------------

-- A channel is not a separate concept: it is normalized to its uploads playlist
-- (UU...) and scanned through the same path. source_type records which kind of
-- source the row came from, so re-scan reporting can tell the user the truth.
CREATE TYPE source_type AS ENUM ('playlist', 'channel', 'link_list');

CREATE TABLE playlists (
    id              bigserial PRIMARY KEY,
    source_type     source_type NOT NULL,
    youtube_ref     text NOT NULL,
    title           text,
    active          boolean NOT NULL DEFAULT true,
    last_synced_at  timestamptz,
    last_cursor     text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT playlists_youtube_ref_key UNIQUE (youtube_ref)
);

COMMENT ON COLUMN playlists.youtube_ref IS
    'The playlist ID. For a channel source this is the uploads playlist (UU...), '
    'never the channel ID, so that one physical source cannot enter twice under '
    'two identities.';

-- ---------------------------------------------------------------------------
-- Videos and membership
-- ---------------------------------------------------------------------------

CREATE TYPE video_state AS ENUM (
    'discovered',
    'transcript_pending',
    'transcript_ready',
    'needs_transcript',
    'enrichment_pending',
    'complete',
    'failed_terminal'
);

CREATE TABLE videos (
    id                 bigserial PRIMARY KEY,
    youtube_video_id   text NOT NULL,
    title              text,
    channel_id         text,
    channel_title      text,
    published_at       timestamptz,
    duration_ms        bigint,
    state              video_state NOT NULL DEFAULT 'discovered',
    unavailable_reason text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),

    -- FR-001: the same video ID maps to one row, across any number of playlists.
    CONSTRAINT videos_youtube_video_id_key UNIQUE (youtube_video_id),
    CONSTRAINT videos_duration_ms_nonnegative CHECK (duration_ms IS NULL OR duration_ms >= 0)
);

COMMENT ON COLUMN videos.channel_id IS
    'The publisher layer of classification (taxonomy.md §0): deterministic, no '
    'LLM involved, and free to filter on.';

CREATE TYPE membership_state AS ENUM ('present', 'removed');

CREATE TABLE playlist_videos (
    id          bigserial PRIMARY KEY,
    playlist_id bigint NOT NULL REFERENCES playlists (id) ON DELETE CASCADE,
    video_id    bigint NOT NULL REFERENCES videos (id) ON DELETE CASCADE,
    position    integer,
    state       membership_state NOT NULL DEFAULT 'present',
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT playlist_videos_playlist_id_video_id_key UNIQUE (playlist_id, video_id)
);

-- FR-002: removing a video from a playlist marks the membership, it never
-- deletes the video. The history stays queryable.

-- ---------------------------------------------------------------------------
-- Transcripts
-- ---------------------------------------------------------------------------

CREATE TABLE transcripts (
    id              bigserial PRIMARY KEY,
    video_id        bigint NOT NULL REFERENCES videos (id) ON DELETE CASCADE,
    provider        text NOT NULL,
    provider_version text,
    language        text NOT NULL,
    is_generated    boolean NOT NULL,
    segments        jsonb NOT NULL,
    transcript_hash text NOT NULL,
    character_count integer NOT NULL,
    segment_count   integer NOT NULL,
    coverage_ratio  double precision,
    provider_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    retrieved_at    timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT transcripts_identity_key
        UNIQUE (video_id, provider, language, transcript_hash),
    CONSTRAINT transcripts_segments_is_array CHECK (jsonb_typeof(segments) = 'array'),
    CONSTRAINT transcripts_segment_count_matches
        CHECK (segment_count = jsonb_array_length(segments)),
    CONSTRAINT transcripts_counts_nonnegative
        CHECK (character_count >= 0 AND segment_count >= 0)
);

COMMENT ON COLUMN transcripts.segments IS
    'Timestamped segments: [{"start_ms": int, "duration_ms": int, "text": str}]. '
    'Timestamps are preserved verbatim; the summary layer cites them as evidence.';

COMMENT ON COLUMN transcripts.transcript_hash IS
    'Hash over the NORMALIZED text. Two fetches that mean the same thing hash the '
    'same and must not trigger enrichment twice (FR-005).';

-- ---------------------------------------------------------------------------
-- Taxonomy
-- ---------------------------------------------------------------------------

CREATE TYPE taxonomy_axis AS ENUM ('topic', 'content_type', 'level', 'purpose', 'language');

CREATE TABLE taxonomy_nodes (
    id              text PRIMARY KEY,
    axis            taxonomy_axis NOT NULL,
    parent_id       text REFERENCES taxonomy_nodes (id),
    slug            text NOT NULL,
    name            text NOT NULL,
    description     text,
    active          boolean NOT NULL DEFAULT true,
    replaced_by_id  text REFERENCES taxonomy_nodes (id),
    taxonomy_version text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT taxonomy_nodes_axis_slug_key UNIQUE (axis, slug),
    CONSTRAINT taxonomy_nodes_parent_not_self CHECK (parent_id IS NULL OR parent_id <> id),
    CONSTRAINT taxonomy_nodes_replaced_by_not_self
        CHECK (replaced_by_id IS NULL OR replaced_by_id <> id)
);

COMMENT ON TABLE taxonomy_nodes IS
    'IDs are immutable and human-assigned. A rename or a re-parent must not break '
    'the ID, because artifacts cite it. Nodes are retired with active=false, never '
    'deleted.';

-- ---------------------------------------------------------------------------
-- Artifacts (LLM output) and provenance
-- ---------------------------------------------------------------------------

CREATE TABLE artifacts (
    id               bigserial PRIMARY KEY,
    video_id         bigint NOT NULL REFERENCES videos (id) ON DELETE CASCADE,
    artifact_type    text NOT NULL,
    input_hash       text NOT NULL,
    model            text NOT NULL,
    provider         text NOT NULL,
    prompt_version   text NOT NULL,
    schema_version   text NOT NULL,
    taxonomy_version text NOT NULL,
    output           jsonb NOT NULL,
    input_tokens     integer,
    output_tokens    integer,
    cost_units       numeric(12, 6),
    created_at       timestamptz NOT NULL DEFAULT now(),

    -- FR-005 + FR-008: the cache key IS the provenance. An artifact cannot exist
    -- without recording what produced it, and an unchanged input cannot produce a
    -- second LLM call.
    CONSTRAINT artifacts_cache_key
        UNIQUE (video_id, artifact_type, input_hash, prompt_version, taxonomy_version)
);

CREATE TABLE video_taxonomy (
    id               bigserial PRIMARY KEY,
    video_id         bigint NOT NULL REFERENCES videos (id) ON DELETE CASCADE,
    artifact_id      bigint NOT NULL REFERENCES artifacts (id) ON DELETE CASCADE,
    taxonomy_node_id text NOT NULL REFERENCES taxonomy_nodes (id),
    confidence       double precision,
    evidence         jsonb NOT NULL DEFAULT '[]'::jsonb,

    CONSTRAINT video_taxonomy_artifact_node_key UNIQUE (artifact_id, taxonomy_node_id),
    CONSTRAINT video_taxonomy_confidence_range
        CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1))
);

-- FR-006/FR-007: the foreign key to taxonomy_nodes is the allowlist. An invented
-- category ID cannot be persisted, because there is no row to point at.

CREATE TYPE proposal_state AS ENUM ('pending', 'accepted', 'merged', 'rejected');

CREATE TABLE taxonomy_proposals (
    id               bigserial PRIMARY KEY,
    taxonomy_version text NOT NULL,
    axis             taxonomy_axis NOT NULL,
    parent_id        text REFERENCES taxonomy_nodes (id),
    proposed_name    text NOT NULL,
    normalized_name  text NOT NULL,
    scope_note       text,
    similar_node_ids text[] NOT NULL DEFAULT '{}',
    occurrence_count integer NOT NULL DEFAULT 1,
    distinct_video_count integer NOT NULL DEFAULT 1,
    evidence         jsonb NOT NULL DEFAULT '[]'::jsonb,
    state            proposal_state NOT NULL DEFAULT 'pending',
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),

    -- Proposals for the same name under the same parent merge into one row, so a
    -- single video can never open a category and 30 videos cannot open 30 copies.
    CONSTRAINT taxonomy_proposals_identity_key
        UNIQUE (taxonomy_version, axis, parent_id, normalized_name),
    CONSTRAINT taxonomy_proposals_counts_positive
        CHECK (occurrence_count > 0 AND distinct_video_count > 0)
);

-- NULLS NOT DISTINCT: a root-level proposal has parent_id IS NULL, and without
-- this the unique constraint above would let unlimited duplicates in at the root.
ALTER TABLE taxonomy_proposals
    DROP CONSTRAINT taxonomy_proposals_identity_key,
    ADD CONSTRAINT taxonomy_proposals_identity_key
        UNIQUE NULLS NOT DISTINCT (taxonomy_version, axis, parent_id, normalized_name);

-- ---------------------------------------------------------------------------
-- Jobs
-- ---------------------------------------------------------------------------

CREATE TYPE job_state AS ENUM ('pending', 'running', 'succeeded', 'failed', 'deferred');

CREATE TABLE jobs (
    id            bigserial PRIMARY KEY,
    job_type      text NOT NULL,
    subject_type  text NOT NULL,
    subject_id    bigint NOT NULL,
    input_hash    text NOT NULL DEFAULT '',
    state         job_state NOT NULL DEFAULT 'pending',
    attempt       integer NOT NULL DEFAULT 0,
    max_attempts  integer NOT NULL DEFAULT 3,
    retry_at      timestamptz NOT NULL DEFAULT now(),
    lease_owner   text,
    lease_expires_at timestamptz,
    error_class   text,
    error_summary text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT jobs_attempt_within_budget CHECK (attempt >= 0 AND attempt <= max_attempts),
    -- A lease is meaningless without an expiry: an owner with no deadline is how a
    -- crashed worker holds a job forever.
    CONSTRAINT jobs_lease_is_complete
        CHECK ((lease_owner IS NULL) = (lease_expires_at IS NULL)),
    CONSTRAINT jobs_running_is_leased
        CHECK (state <> 'running' OR lease_owner IS NOT NULL)
);

-- Only ONE active job per subject. Terminal rows are excluded, so the same video
-- can be reprocessed later without tripping over its own history.
CREATE UNIQUE INDEX jobs_active_identity_key
    ON jobs (job_type, subject_type, subject_id, input_hash)
    WHERE state IN ('pending', 'running', 'deferred');

CREATE INDEX jobs_claimable_idx
    ON jobs (job_type, retry_at)
    WHERE state IN ('pending', 'deferred');

-- ---------------------------------------------------------------------------
-- Sync visibility
-- ---------------------------------------------------------------------------

CREATE TABLE sync_runs (
    id            bigserial PRIMARY KEY,
    playlist_id   bigint NOT NULL REFERENCES playlists (id) ON DELETE CASCADE,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    seen_count    integer NOT NULL DEFAULT 0,
    new_count     integer NOT NULL DEFAULT 0,
    skipped_count integer NOT NULL DEFAULT 0,
    removed_count integer NOT NULL DEFAULT 0,
    cursor        text,
    error_class   text,
    error_summary text,

    CONSTRAINT sync_runs_counts_nonnegative CHECK (
        seen_count >= 0 AND new_count >= 0 AND skipped_count >= 0 AND removed_count >= 0
    )
);

COMMENT ON TABLE sync_runs IS
    'Re-scanning must be cheap AND visible: the user is told seen / new / already '
    'present (skipped) / removed, rather than watching a silent no-op.';
