-- Per-source recurrence policy. The timer only enqueues due work; discovery
-- remains in the supervised worker.

ALTER TABLE playlists
    ADD COLUMN sync_interval_hours integer NOT NULL DEFAULT 12,
    ADD CONSTRAINT playlists_sync_interval_hours_positive
        CHECK (sync_interval_hours BETWEEN 1 AND 168);

UPDATE playlists
   SET next_scheduled_at = now() + make_interval(hours => sync_interval_hours)
 WHERE active
   AND source_type <> 'link_list'
   AND next_scheduled_at IS NULL;
