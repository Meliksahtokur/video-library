-- Scheduling and operational state belong to the existing source row. Sync
-- attempts themselves remain append-only in sync_runs.

ALTER TABLE playlists
    ADD COLUMN last_attempt_at timestamptz,
    ADD COLUMN last_success_at timestamptz,
    ADD COLUMN last_error text,
    ADD COLUMN next_scheduled_at timestamptz;

CREATE INDEX playlists_active_schedule_idx
    ON playlists (next_scheduled_at, id) WHERE active;
CREATE INDEX sync_runs_playlist_newest_idx
    ON sync_runs (playlist_id, finished_at DESC, id DESC);
