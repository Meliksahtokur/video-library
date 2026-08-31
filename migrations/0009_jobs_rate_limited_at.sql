-- The escalation counter needs "when did this job observe a 429", which is not
-- the same question as "when was this row last touched". `updated_at` answers
-- the second, and the breaker's own collateral `defer_queue` write bumps it —
-- so a 429 that had aged out of the escalation window was resurrected as fresh
-- evidence every time the circuit opened. Measured 2026-07-20: a 40-minute-old
-- rate limit reappeared in a 15-minute window after one circuit opening.
--
-- This column records the event, and only the per-job defer path writes it.
ALTER TABLE jobs ADD COLUMN rate_limited_at timestamptz;

-- The counter filters on job_type and this column; the partial index keeps that
-- read cheap without carrying rows that can never match.
CREATE INDEX jobs_rate_limited_at_idx
    ON jobs (job_type, rate_limited_at)
 WHERE rate_limited_at IS NOT NULL;
