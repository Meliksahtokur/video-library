# `is-motoru` Pattern Inventory

Source snapshot: `/home/melik/is-motoru`, commit `d24f0b6` (local review,
2026-07-16). These paths are design evidence; `video-library` does not import
this repository at runtime.

## Patterns to take

- The structured LLM provider protocol: `AIProvider.structured_extract` in
  `src/is_motoru/protocols.py`.
- Separating adapter, storage and callback boundaries with Protocols.
- Rules first, keyword fallback second, with an explicit fallback category:
  `src/is_motoru/intelligence/categorize.py`.
- Hashing normalized content to cut off reprocessing.
- Per-source/per-item error isolation with a counted result: `_run_source_config`
  in `scripts/run_pipeline.py`.

## Parts deliberately not taken

- The listing-domain `EnrichedJob`, compensation and source models.
- The Fetch Ladder and the anti-bot/browser layers.
- The existing pipeline runner.
- `SourceConfig.cron_schedule`: the field exists but no real scheduler was ever
  implemented. See `src/is_motoru/models.py` and the "Schedule / cron yok" note
  in `docs/pipeline-notes.md`.
- The two-step `check_content_hash` + upsert novelty detection. By the source's
  own note it is adequate for a single process and racy across processes. See
  `src/is_motoru/store/supabase_store.py::upsert_job`. Here an atomic Postgres
  constraint/upsert is used instead.

## The tools-bank boundary

Source snapshot: `/home/melik/tools-bank`, commit `b97d794`.
`scripts/event_bus.py` defines itself as a passive JSONL log and wake-up trigger;
it only reads mailbox/registry state. For that reason no MVP executor or
scheduler is built here. Later, only the event-name, bounded-payload and
derived-status patterns are worth borrowing.
