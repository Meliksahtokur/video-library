# ADR-0014: Hermes as a second LLM agent

- Status: **Accepted**
- Date: 2026-07-20
- Builds on: ADR-0006 (core/tool boundary), ADR-0011 (control-panel hybrid execution), ADR-0012 (worker daemon), ADR-0013 (agent and model selection)

## Decision

The worker may be pointed at **Hermes** as a second LLM agent. Hermes is an
optional local CLI adapter — the Codex adapter remains the default and is
fully supported. The control panel and the daemon selection code learn about
Hermes only at discovery time; the rest of the engine is unchanged.

Hermes's structured one-shot surface is what we drive, because it satisfies
the `LlmProvider` contract directly while keeping the prompt on disk and the
provider pinned. The surface was added to the live Hermes install
(commit `a9a2f8e89` cherry-picked into `/home/melik/.hermes/hermes-agent`,
sources in worktree `/home/melik/dev/hermes-agent-structured-oneshot`).

## Why a second adapter, not a CodeX wrapper

The `LlmProvider` protocol is what the worker calls. Hermes implements it as
a separate adapter because the two CLIs differ in four load-bearing ways
that would silently produce a broken adapter if assumed identical:

| Concern | Codex | Hermes one-shot |
|---|---|---|
| Result delivery | `-o output.json` (read from disk) | stdout, exactly one JSON object; empty on every failure |
| Prompt delivery | stdin via trailing `-` | `--prompt-file PATH` (write into the private temp dir) |
| Failure signal | nonzero exit + stderr | distinct exit codes (2 usage, 3 provider, 4 non-JSON, 5 schema mismatch) |
| Token usage | `--json` event stream → `turn.completed.usage` | not available at all |

We do not pretend those are the same. Two adapters is honest; a wrapper that
absorbed the differences would have hidden them.

## Pinned provider and process-local reasoning

Every Hermes invocation explicitly selects `--provider ollama-cloud` and the
selected `--model`. Omitting the provider does not mean "default"; it means
Hermes resolves from `~/.hermes/config.yaml`, a file we neither control nor
record. Reasoning effort (`low`, `medium`, or `high`) is sent as
`--reasoning-effort` on every call. The flag is the only way to influence
reasoning per invocation; there is no documented "global" override in
`hermes --json-schema` mode that would let us mutate the user's persistent
configuration, and we are not adding one.

The three effort values are exactly the ones Hermes's surface accepts. A
fourth value (Codex's `minimal` or anything else) is rejected with
`HermesUsageError` before any subprocess is spawned.

## Local catalogue source

`HERMES_CATALOGUE_PATH` defaults to
`/home/melik/.hermes/ollama_cloud_models_cache.json`. The file is written by
Hermes itself, not by this repo. We read it deterministically (alphabetical,
deduplicated, non-string and blank entries skipped) and never touch the
network from a web request. Missing, unreadable, malformed, or empty
catalogues make Hermes simply absent from the discovered agents mapping; the
panel renders the existing "no agent CLI" affordance in practice by hiding
Hermes in the dropdown.

`discover_agents()` re-reads the file on every call, so a changed catalogue
reaches the panel on the next page load with no restart and no deploy.

### Known gap: nothing refreshes the catalogue on our behalf

Recorded 2026-07-20 as accepted-for-now, not as a solved problem. An earlier
draft of this ADR claimed an "operator-side refresh step outside this repo";
no such step exists. The real chain is:

- Hermes writes the cache with a one-hour TTL
  (`hermes_cli/models.py::_OLLAMA_CLOUD_CACHE_TTL`), but only when something
  invokes its model-listing paths (`hermes model`, model setup, model switch).
- Our enrichment invocations use the structured one-shot surface, which never
  triggers that refresh.
- `load_hermes_catalogue()` reads `cached_at` into `HermesCatalogue` and then
  **never consults it**. There is no staleness check anywhere.

So the catalogue is only as fresh as the last unrelated Hermes model command
the operator happened to run. Consequences we are currently living with:

- A newly published Ollama Cloud model does not appear until something else
  refreshes the cache.
- A withdrawn model stays selectable and fails at call time as
  `HermesProviderError` (exit 3) rather than being filtered out up front.
- An arbitrarily old cache is used as if it were current, with no warning in
  the panel or the logs.

Follow-up options, cheapest first, none implemented:

1. Consume `cached_at` — surface catalogue age in the panel and log a warning
   past a threshold. Honest, small, no new moving parts.
2. Add an explicit operator refresh command (e.g. `video-library agents
   refresh`) that force-refreshes Hermes's cache outside the request path.
3. Give Codex the same treatment; its `CODEX_MODELS` tuple is a hard-coded
   literal and has no discovery story at all, so today *both* adapters need a
   human in the loop, just at different points.

Also outstanding: `DEFAULT_CATALOGUE_PATH` is a hard-coded absolute path under
one developer's home directory. The `HERMES_CATALOGUE_PATH` override makes it
usable elsewhere, but the default should be derived (e.g. from `Path.home()`
or `HERMES_HOME`) before this repo runs anywhere but this machine.

## Tool isolation

Every Hermes subprocess runs with `--no-tools` and in a fresh
`tempfile.TemporaryDirectory`. The provider is pinned. No MCP servers, no
skills/plugins, no shell/browser tools, no session resume, no ability to
modify the repository. A transcript is untrusted data; the structured
one-shot surface is the smallest possible blast radius Hermes offers.

## Fallback behaviour

There is **no fallback provider**. If `ollama-cloud` returns a capacity
error, the failure is surfaced to the worker as `HermesProviderError`; no
alternative provider is silently tried. This is different from Codex's
behaviour because the goal of the Hermes adapter is to give the operator
control over which provider actually runs, and silent fallback defeats that
control.

## Token counts

The structured one-shot contract is "exactly one JSON object on stdout and
nothing else", so there is no usage channel to read. `HermesResponse`
reports `input_tokens=None` and `output_tokens=None`. `worker.py` already
coalesces with `or 0` (`worker.py:336-337`) and `storage.py:624` accepts
`int | None`, so the artifact is written correctly. The dashboard's token
aggregation (`reads.py:264`, `sum(output_tokens)`) counts Hermes enrichment
as zero. We do not try to recover the numbers by parsing stderr, adding a
second Hermes call, or loosening the stdout contract.

## Wall-clock bound and pre-call input guard

The default timeout is one hour per video (`HERMES_DEFAULT_TIMEOUT_SECONDS = 3600`).
It is enforced in two places: Hermes's own `--oneshot-timeout` deadline, and
`subprocess.run(timeout=...)` for a hard kill if Hermes ignores its own
deadline.

A cheap pre-call input guard rejects a prompt whose character length exceeds
`MAX_PROMPT_CHARS = 2_000_000`. The structured one-shot surface exposes no
`--max-tokens` flag, so the wall-clock ceiling and the input guard are the
two enforced budget points. Both thresholds are tunable and recorded in the
adapter module, not duplicated here.

## Discovery and the registry

`AgentSpec` is `frozen=True, slots=True` with `models: tuple[str, ...]`. We
keep the Hermes static parts (`name`, `binary`, factory, efforts, default
effort) at import time in a `HERMES_SPEC_TEMPLATE` and build the live
`AgentSpec` inside `discover_agents()` with the catalogue. This avoids
import-time file reads and keeps the test seam clean: tests can set
`HERMES_CATALOGUE_PATH` per-test, no global state. The resolver remains
pure — it does not read files or spawn subprocesses, it only consults the
discovered mapping.

## UI regression fixed at the same time

The existing `_agents.html` rendered model and effort selects from
`discovered[0]`, which was correct by accident while Codex was the only
agent. With two agents discovered and a non-first agent selected, that
template rendered the wrong catalogue. We now render the model and effort
selects from the *selected* spec, surfaced as `selected_spec` in the
`agent_settings` read. A regression test
(`tests/test_admin.py::test_agents_panel_renders_selected_agent_models_and_efforts`)
locks this in: two agents discovered, the non-first one selected, the
rendered `<option>` sets must belong to the selected agent.

## Consequences

- A second LLM tool exists; the core (taxonomy, provenance, idempotency)
  is untouched.
- The Hermes selection flows through the same persisted/CLI/echo plumbing
  as Codex (ADR-0013).
- Three new failure modes are distinct in the worker's job
  classification: `HermesUsageError` (adapter bug), `HermesProviderError`
  (provider call failed), `HermesSchemaMismatchError` (response not JSON
  or not an object), `HermesResponseInvalidError` (response failed schema
  validation). The exact mapping is recorded in
  `src/video_library/adapters/hermes.py`.
- The dashboard counts Hermes enrichment tokens as zero. That is
  acceptable and explicit.

## References

- `docs/structured-oneshot.md` in the Hermes install (upstream contract)
- `src/video_library/adapters/hermes.py`
- `src/video_library/adapters/hermes_catalogue.py`
- `src/video_library/adapters/registry.py` (`HERMES_SPEC_TEMPLATE`,
  `_hermes_spec_with_catalogue`)
- `src/video_library/web/templates/admin/_agents.html` (selected-render fix)
- `tests/test_hermes.py`, `tests/test_hermes_catalogue.py`,
  `tests/test_agents.py`, `tests/test_admin.py`
