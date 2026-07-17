-- Record the model settings that produced an artifact.
--
-- `model` alone does not identify what produced the output. Reasoning effort
-- changes the answer, and the adapter was passing no effort flag at all — so the
-- CLI silently inherited whatever `~/.codex/config.toml` happened to say. The
-- artifact therefore depended on a machine-local file that this project neither
-- controls nor records: two runs of the same prompt could differ, invisibly.
--
-- This column is provenance, not a cache key. `model` itself is already outside
-- artifacts_cache_key, so keying on effort would be inconsistent, and it would
-- invalidate every existing artifact to buy nothing.

ALTER TABLE artifacts
    ADD COLUMN model_options jsonb NOT NULL DEFAULT '{}';

-- The 21 artifacts written on 2026-07-17 ran with reasoning_effort=high, which we
-- know from ~/.codex/config.toml (set 2026-07-09, before the run) rather than
-- from anything we recorded at the time. That is an inference, so it is stored as
-- one: a later reader must be able to tell a measurement from a reconstruction.
UPDATE artifacts
   SET model_options = '{"reasoning_effort": "high", "recorded": "inferred"}'
 WHERE model_options = '{}'
   AND provider = 'codex';
