-- Name and enforce the source-sync summary semantics used by the core.
--
-- "Skipped" was ambiguous: an already-known video is still persisted as a
-- membership and its metadata may be refreshed. The public count is therefore
-- "already present", and every returned identity belongs to exactly one of the
-- new or already-present buckets.

ALTER TABLE sync_runs
    RENAME COLUMN skipped_count TO already_present_count;

ALTER TABLE sync_runs
    DROP CONSTRAINT sync_runs_counts_nonnegative,
    ADD CONSTRAINT sync_runs_counts_valid CHECK (
        seen_count >= 0
        AND new_count >= 0
        AND already_present_count >= 0
        AND removed_count >= 0
        AND seen_count = new_count + already_present_count
    );
