-- Immutable user-visible history for Add Videos. A submission is an attempt;
-- its items are the individual references resolved by that attempt. Neither is
-- updated to make a later retry look like the original event.

CREATE TABLE ingest_submissions (
    id              bigserial PRIMARY KEY,
    raw_input       text NOT NULL,
    input_kind      text NOT NULL,
    canonical_url   text,
    status          text NOT NULL,
    failure_summary text,
    rerun_of_id     bigint REFERENCES ingest_submissions (id),
    is_legacy       boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT ingest_submissions_status_not_blank CHECK (btrim(status) <> ''),
    CONSTRAINT ingest_submissions_kind_not_blank CHECK (btrim(input_kind) <> ''),
    CONSTRAINT ingest_submissions_legacy_has_no_rerun CHECK (NOT is_legacy OR rerun_of_id IS NULL)
);

CREATE TABLE ingest_submission_items (
    id              bigserial PRIMARY KEY,
    submission_id   bigint NOT NULL REFERENCES ingest_submissions (id) ON DELETE CASCADE,
    raw_item_ref    text NOT NULL,
    input_kind      text NOT NULL,
    canonical_url   text,
    video_id        bigint REFERENCES videos (id) ON DELETE SET NULL,
    playlist_id     bigint REFERENCES playlists (id) ON DELETE SET NULL,
    status          text NOT NULL,
    failure_summary text,
    created_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT ingest_submission_items_status_not_blank CHECK (btrim(status) <> ''),
    CONSTRAINT ingest_submission_items_kind_not_blank CHECK (btrim(input_kind) <> '')
);

CREATE INDEX ingest_submissions_newest_idx
    ON ingest_submissions (created_at DESC, id DESC);
CREATE INDEX ingest_submissions_canonical_url_idx
    ON ingest_submissions (canonical_url) WHERE canonical_url IS NOT NULL;
CREATE INDEX ingest_submissions_search_idx
    ON ingest_submissions
    USING gin (to_tsvector('simple', raw_input || ' ' || COALESCE(canonical_url, '')));

CREATE INDEX ingest_submission_items_submission_idx
    ON ingest_submission_items (submission_id, created_at, id);
CREATE INDEX ingest_submission_items_video_idx
    ON ingest_submission_items (video_id) WHERE video_id IS NOT NULL;
CREATE INDEX ingest_submission_items_playlist_idx
    ON ingest_submission_items (playlist_id) WHERE playlist_id IS NOT NULL;
CREATE INDEX ingest_submission_items_status_idx
    ON ingest_submission_items (status);
CREATE INDEX ingest_submission_items_canonical_url_idx
    ON ingest_submission_items (canonical_url) WHERE canonical_url IS NOT NULL;

-- Existing rows contain only resolved identities. They cannot truthfully tell
-- us what a person pasted, so these records explicitly say reconstructed.
INSERT INTO ingest_submissions (raw_input, input_kind, canonical_url, status, is_legacy)
SELECT format('legacy video %s', v.youtube_video_id),
       'video',
       format('https://www.youtube.com/watch?v=%s', v.youtube_video_id),
       'legacy',
       true
  FROM videos v
 WHERE NOT EXISTS (
     SELECT 1
       FROM ingest_submissions s
      WHERE s.is_legacy
        AND s.input_kind = 'video'
        AND s.canonical_url = format('https://www.youtube.com/watch?v=%s', v.youtube_video_id)
 );

INSERT INTO ingest_submission_items (
    submission_id, raw_item_ref, input_kind, canonical_url, video_id, status
)
SELECT s.id,
       s.raw_input,
       'video',
       s.canonical_url,
       v.id,
       'legacy'
  FROM ingest_submissions s
  JOIN videos v ON s.canonical_url = format('https://www.youtube.com/watch?v=%s', v.youtube_video_id)
 WHERE s.is_legacy
   AND s.input_kind = 'video'
   AND NOT EXISTS (
       SELECT 1 FROM ingest_submission_items i WHERE i.submission_id = s.id
   );

INSERT INTO ingest_submissions (raw_input, input_kind, canonical_url, status, is_legacy)
SELECT format('legacy source %s', p.youtube_ref),
       p.source_type::text,
       CASE WHEN p.source_type = 'channel' AND p.youtube_ref LIKE '@%'
            THEN format('https://www.youtube.com/%s/videos', p.youtube_ref)
            ELSE format('https://www.youtube.com/playlist?list=%s', p.youtube_ref)
       END,
       'legacy',
       true
  FROM playlists p
 WHERE p.source_type <> 'link_list'
   AND NOT EXISTS (
       SELECT 1
         FROM ingest_submissions s
        WHERE s.is_legacy
          AND s.input_kind = p.source_type::text
          AND s.canonical_url = CASE
              WHEN p.source_type = 'channel' AND p.youtube_ref LIKE '@%'
                  THEN format('https://www.youtube.com/%s/videos', p.youtube_ref)
              ELSE format('https://www.youtube.com/playlist?list=%s', p.youtube_ref)
          END
   );

INSERT INTO ingest_submission_items (
    submission_id, raw_item_ref, input_kind, canonical_url, playlist_id, status
)
SELECT s.id,
       s.raw_input,
       s.input_kind,
       s.canonical_url,
       p.id,
       'legacy'
  FROM ingest_submissions s
  JOIN playlists p ON s.canonical_url = CASE
      WHEN p.source_type = 'channel' AND p.youtube_ref LIKE '@%'
          THEN format('https://www.youtube.com/%s/videos', p.youtube_ref)
      ELSE format('https://www.youtube.com/playlist?list=%s', p.youtube_ref)
  END
 WHERE s.is_legacy
   AND s.input_kind = p.source_type::text
   AND NOT EXISTS (
       SELECT 1 FROM ingest_submission_items i WHERE i.submission_id = s.id
   );
