# Goal: Add Hermes + Ollama Cloud as a selectable enrichment agent

Repository: `/home/melik/video-library`  
Base branch: `agent/control-panel`  
Implement this goal directly in this worktree. The current worktree deliberately
contains uncommitted agent-selection work (`app_settings`, the registry, CLI, and
`/admin/agents`). It is the base for this task. Do not reset, stash, discard, or
reimplement it; inspect it first and extend it carefully.

## Objective

Add **Hermes Agent** as a second `LlmProvider` adapter for enrichment. It must
use only Hermes's authenticated **`ollama-cloud`** provider and allow the user to
choose an available Ollama Cloud model plus exactly `low`, `medium`, or `high`
reasoning effort from the existing `/admin` agent-and-model control panel.

The existing Codex adapter remains fully supported and remains the default. This
is a global daemon selection applied by restart, not a per-job routing policy.

## Non-negotiable behavior

1. **Same provider contract.** The Hermes adapter implements the existing
   `LlmProvider` protocol and returns the same structured response shape used by
   `run_enrichment_worker`. Do not change the protocol, enrichment schema,
   worker artifact/provenance writing, cache key semantics, taxonomy validation,
   or the single-call-per-video behavior.
2. **Pinned provider.** Every Hermes enrichment invocation explicitly selects
   provider `ollama-cloud` and the selected model. It must never silently use
   Hermes's configured default provider/model, OpenRouter, a local Ollama server,
   or a fallback provider.
3. **Reasoning is real.** The choices displayed and persisted for Hermes are
   exactly `low`, `medium`, and `high`; the selected value must be transmitted to
   Hermes for that invocation. Do not merely record it in `model_options` or
   mutate the user's persistent Hermes configuration. If the currently installed
   Hermes CLI has no documented safe per-invocation path, inspect its local source
   and official Hermes documentation before choosing an implementation. A
   configuration override must be process-local and temporary; no edit to
   `~/.hermes/config.yaml` is allowed.
4. **No agent tools.** A transcript is untrusted data. The Hermes subprocess must
   run with no MCP servers, no skills/plugins that grant tools, no shell/browser
   tools, no session resume, and no ability to modify the repository. Use a fresh
   temporary working directory and the installed Hermes CLI's documented
   non-interactive mode. Do not substitute `--yolo`, an interactive TUI, or a
   normal reusable agent chat for a constrained provider call.
5. **Structured output is mandatory.** Obtain one JSON object matching
   `OUTPUT_SCHEMA`, parse it strictly, and reject non-object/non-JSON output with
   a Hermes-specific adapter error. Prompt wording alone is not proof of a
   structured-output guarantee: use Hermes's supported structured-output facility
   if one exists. If the installed Hermes surface cannot provide this safely and
   reproducibly, stop and report the exact proved limitation instead of landing a
   fragile regex/Markdown-fence parser.
6. **No request-path work.** `GET /admin`, `GET /admin/agents`, and
   `POST /admin/agents/select` stay DB/UI work only. They must not invoke Hermes,
   contact Ollama Cloud, refresh a remote model catalogue, or restart the worker.
   The POST still only writes `llm.agent`, `llm.model`, and
   `llm.reasoning_effort`; restart remains the user's explicit apply action.
7. **Truthful availability and fallback.** An unavailable `hermes` executable or
   unavailable/empty Ollama Cloud model catalogue makes Hermes undiscoverable in
   the panel. A saved but now unavailable Hermes selection falls back through the
   existing resolver with a warning; it must not crash-loop the service. The
   daemon's `llm.active.*` echo must report the post-fallback agent, model, and
   effort actually used.
8. **Preserve existing security and scope boundaries.** Do not add a
   `tools-bank` dependency. Do not alter `worker_service.py`, systemd unit
   contents, `worker.py` provenance code, prior applied migrations (`0001`–
   `0008`), public viewer JavaScript policy, or private Hermes credentials/cache
   files. Never print transcripts, credentials, auth headers, video IDs, or full
   prompts in tests/logs/docs.

## Prerequisite: RESOLVED 2026-07-20 — read this before re-doing reconnaissance

The blocker this goal anticipated ("if the installed Hermes surface cannot
provide [structured output] safely and reproducibly, stop and report") **was hit,
was solved upstream, and is now deployed.** Do not re-derive it; do not rebuild
it. The facts below are verified on this machine as of 2026-07-20 09:20.

**1. The interface exists: structured one-shot mode.** Hermes now has a
non-interactive, zero-tool, schema-constrained single-call surface that satisfies
requirements 2, 3, 4, and 5 of this goal simultaneously:

```bash
hermes --json-schema PATH --prompt-file PATH --no-tools \
       --provider ollama-cloud --model MODEL --reasoning-effort LEVEL \
       [--oneshot-timeout SECONDS]
```

Contract, all verified by tests + subprocess smoke: exactly one provider HTTP
request (no retry, no fallback to another provider/model — `call_llm` is invoked
with `allow_retry=False, allow_fallback=False`); `tools=None`; native
`response_format={"type":"json_schema",...}`; per-invocation reasoning that never
writes `~/.hermes/config.yaml`; no MCP/skills/hooks/session startup; exactly one
JSON object on stdout on success; **nonzero exit with empty stdout on every
failure path** (exit 2 usage, 3 provider, 4 non-JSON, 5 schema mismatch).
`-z/--oneshot`, `--resume`, and `--continue` are rejected with exit 2.
Read `docs/structured-oneshot.md` in the Hermes install for the full contract.

**2. It is deployed to the live install.** Commit `a9a2f8e89` is cherry-picked
onto `main` in `/home/melik/.hermes/hermes-agent` (the git install backing
`/home/melik/.local/bin/hermes`), and `jsonschema` 4.26.0 is present in that
venv. Verified live: the flags appear in `hermes --help`, and the exit-2 gate
returns 2 with empty stdout. Upstream source of truth is the worktree
`/home/melik/dev/hermes-agent-structured-oneshot` (branch
`agent/structured-oneshot-cli`, commit `5c38e9712`) — unpushed, since there is no
write access to `NousResearch/hermes-agent` and no fork. Treat the carried commit
as a local deployment that a future `hermes update` could drop; if the flags ever
disappear from `--help`, re-carry it rather than weakening the adapter.

**3. The Ollama Cloud catalogue source exists locally.**
`/home/melik/.hermes/ollama_cloud_models_cache.json` is the deterministic local
file to read for the model list — no network call from a web request needed, so
the "explicit operator refresh path" escape hatch in the Design section is NOT
required. Its verified shape (2026-07-20) is:

```json
{"models": ["<18 model name strings>"], "cached_at": 1784526000.0}
```

Read it behind one small adapter function. `cached_at` is a float epoch, so
freshness policy is expressible without a new format. Handle missing file,
unreadable file, non-JSON, non-object root, missing/empty `models`, non-list
`models`, non-string and duplicate entries, and return a deterministic order.
Its contents are environmental data: do not commit the file, do not hard-code
the model names into the repository, and derive the panel's model list from it
at runtime rather than from a literal tuple like `CODEX_MODELS`.

Everything below stands as written. Requirement 5's stop-and-report clause is
already discharged.

## Required reconnaissance before editing

Read `AGENTS.md` if present, `HANDOFF.md`, ADR-0006, ADR-0011, ADR-0012,
ADR-0013, `src/video_library/adapters/registry.py`, `adapters/codex.py`,
`protocols.py`, `cli.py`, `reads.py`, `storage.py`, and existing agent/admin/
daemon tests.

Confirm the deployed Hermes facts above still hold before coding (cheap, and it
catches a reverted install):

```bash
command -v hermes
hermes --help | grep -- --json-schema
test -s /home/melik/.hermes/ollama_cloud_models_cache.json && echo catalogue-ok
```

If `--json-schema` is absent, stop: the carried commit was lost and must be
re-deployed before this goal is implementable. Do not fall back to `hermes chat`,
`--yolo`, or a Markdown-fence parser.

Before coding, state in your working notes which supported Hermes interface
satisfies each requirement. If a necessary interface is absent, report that as a
blocker with command/source evidence and make no weakened adapter.

## Design requirements

### 1. Adapter

Create `src/video_library/adapters/hermes.py` in the style of `codex.py`.

- Give errors and response types Hermes-specific names.
- Its constructor takes `model`, `reasoning_effort`, `timeout_seconds`, and an
  injectable executable/runner seam suitable for subprocess tests.
- Set `name = "hermes"`, retain the actual model string, and expose
  `model_options` containing the actually transmitted provider
  (`ollama-cloud`) and reasoning effort. Provenance must distinguish a Hermes
  Ollama Cloud result from Codex.
- Never log the transcript or entire provider response.
- Keep any temporary files/directories private and cleaned up.

**Do not copy `codex.py`'s I/O shape.** Codex and Hermes differ in four ways that
will silently produce a broken adapter if assumed identical:

| Concern | Codex (`codex.py`) | Hermes structured one-shot |
| --- | --- | --- |
| Result delivery | `-o output.json` file, read from disk | **stdout**, exactly one JSON object; stdout is **empty on every failure** |
| Prompt delivery | stdin via trailing `-` | `--prompt-file PATH` (write into the private temp dir) or `-` for stdin |
| Failure signal | nonzero exit + stderr | distinct exit codes, see below |
| Token usage | `--json` event stream → `turn.completed.usage` | **not available at all** |

Required invocation shape (every flag explicit, none omitted):

```
hermes --json-schema <tmp>/schema.json --prompt-file <tmp>/prompt.txt --no-tools \
       --provider ollama-cloud --model <selected> --reasoning-effort <low|medium|high> \
       --oneshot-timeout <seconds>
```

`--provider ollama-cloud` is mandatory on every call. Omitting it does not mean
"default"; it means Hermes resolves from `~/.hermes/config.yaml`, a machine-local
file we neither control nor record — the same reasoning as the `codex.py:119-122`
comment. The prompt must never reach `argv`: a transcript is far too large.

Map the documented exit codes to distinct, concise errors rather than one generic
"nonzero exit" message; the caller can act on the difference:

| Exit | Meaning | Adapter treatment |
| --- | --- | --- |
| 0 | success | parse stdout as the result object |
| 2 | usage/validation error, no provider contact | adapter/config bug — surface loudly |
| 3 | provider call failed | provider failure |
| 4 | response was not JSON, or not an object | provider returned unusable output |
| 5 | response failed schema validation | provider returned unusable output |

**Token counts are unavailable and that is accepted.** The structured one-shot
contract is "exactly one JSON object on stdout and nothing else", so there is no
usage channel to read. Return `None` for both `input_tokens` and `output_tokens`.
This is safe: `worker.py:336-337` already coalesces with `or 0` and
`storage.py:624` accepts `int | None`. Known and accepted consequence: the
dashboard's token aggregation (`reads.py:264`, `sum(output_tokens)`) counts
Hermes enrichment as zero. Do **not** try to recover the numbers by parsing
stderr, adding a second Hermes call, or loosening the stdout contract — record
the limitation in the ADR instead.

#### Runaway/stuck protection

The real risk is not cost per call, it is a job that never returns. Bound it in
two places, because a subprocess that ignores its own deadline must still die:

1. `--oneshot-timeout <timeout_seconds>` — Hermes's own deadline.
2. `subprocess.run(..., timeout=timeout_seconds + small_grace)` — our hard kill,
   raising the Hermes-specific timeout error.

Default `timeout_seconds` is **3600** (one hour per video). The ceiling is
generous on purpose: it must never interrupt legitimate summarization, while a
genuine hang still trips it. Treat the number as tunable, not sacred.

Add a cheap **pre-call input guard**: before spawning Hermes, reject a prompt
whose size is absurd for this job (estimate from character length; do not add a
tokenizer dependency). This catches a pathological transcript before any time or
quota is spent, and its threshold is likewise tunable. A rejected prompt raises
the Hermes-specific error and must not be retried. Note that a *token* ceiling
cannot be enforced through this surface — the structured one-shot CLI exposes no
max-tokens flag — so the input guard plus the wall clock are the enforcement
points. Do not invent a flag that does not exist.

### 2. Catalogue and registry

Extend the registry without compromising its pure selection logic.

- Add `HERMES_SPEC` with `name="hermes"`, `binary="hermes"`, the Hermes
  factory, default reasoning effort `high`, and exactly the three permitted
  efforts above.
- Add Hermes only when the CLI exists **and** a validated Ollama Cloud catalogue
  is available locally. The catalogue lookup must be deterministic and testable;
  it must not make a network call from a web request. The local source is already
  identified in the Prerequisite section, so the "no stable local source" escape
  hatch does not apply — read that file behind one small adapter function with
  explicit malformed/missing handling.

**Structural note — `AgentSpec` cannot hold Hermes's models as written.**
`AgentSpec` is `frozen=True, slots=True` with `models: tuple[str, ...]`, and
`AGENT_SPECS = {CODEX_SPEC.name: CODEX_SPEC}` is built at *import* time.
Codex's models are a literal tuple, so that works. Hermes's models come from a
file read at *discovery* time and must not be read at import (untestable, and it
would make module import depend on a machine-local file). Resolve this
explicitly rather than improvising:

- Build the Hermes `AgentSpec` inside `discover_agents()`, populating `models`
  from the catalogue loader at call time; keep the static parts (`name`,
  `binary`, `factory`, efforts, default effort) as a module-level template.
- `discover_agents()` returns Hermes only when the binary exists **and** the
  loader yields a non-empty validated model list; otherwise Hermes is simply
  absent from the returned dict.
- Keep `resolve_llm_selection()` pure: it must continue to take the discovered
  mapping and settings and decide, with no file or subprocess access of its own.
  Its existing `requested_model not in spec.models` validation then works
  unchanged for Hermes.
- The loader is called per discovery. Keep it cheap and side-effect free; if you
  add caching, it must be invalidatable in tests and must not mask a file that
  disappeared.
- Preserve model strings exactly as Hermes/Ollama Cloud supplies them. Do not
  invent a low/medium/high *model* mapping: reasoning is a separate setting.
- The UI catalogue contains the discovered Hermes models plus its three efforts;
  the model/effort select repopulation works on initial render and after an HTMX
  swap. A missing catalogue must render an honest unavailable state, not an empty
  selectable Hermes entry.

**In scope: fix the `discovered[0]` initial-render bug.** `_agents.html`
currently renders the model and effort options from the *first discovered agent*,
not the *selected* one:

```jinja
{% for model in discovered[0].models %}
{% for effort in discovered[0].reasoning_efforts %}
```

With Codex as the only agent this is correct by accident. The moment Hermes
exists it breaks: with Hermes saved as the selection and Codex first in the
mapping, the first render shows Codex's models under a Hermes selection, and the
effort list is wrong too (Codex offers `minimal|low|medium|high`, Hermes offers
exactly `low|medium|high`). The HTMX swap path then silently disagrees with the
server render.

Render both selects from the **currently selected** agent's spec, and add a
regression test that fails on the old behavior: two agents discovered, the
non-first one selected, assert the rendered `<option>` sets belong to the
selected agent. Do not "fix" this by reordering the mapping or by relying on
JavaScript to correct the server's output after load.
- Keep resolver precedence unchanged: CLI flags > saved selection > adapter
  defaults. A Hermes CLI flag selection must work for both `worker --loop` and
  one-shot `worker --queue enrichment`; only the daemon writes `llm.active.*`.

### 3. UI and persistence

Use the existing `app_settings` keys and `/admin/agents/select` endpoint; no new
settings table or migration is required for selection itself.

- The panel validates a Hermes model against the local discovered catalogue and
  validates reasoning against `low|medium|high` before writing. Invalid agent,
  model, effort, missing Hermes executable, and missing catalogue must write
  nothing and return the existing accessible error-fragment pattern.
- The currently selected/running/pending-restart display works equally for Codex
  and Hermes. Never claim that a saved Hermes setting is running before the
  daemon echo exists.
- Update ADR-0013 or add a narrowly scoped follow-up ADR explaining why Hermes
  is an optional local CLI adapter, the `ollama-cloud` pin, catalogue freshness,
  process-local reasoning configuration, tool isolation, fallback behavior, the
  accepted absence of Hermes token counts, and the one-hour wall-clock bound.

## Tests

Follow current pytest/PostgreSQL conventions. Add focused tests rather than
loosening existing assertions.

1. Hermes catalogue loader: valid local data, missing data, malformed data,
   duplicate/non-string values, deterministic order, and no network/subprocess
   call from `agent_settings`.
2. Registry discovery: Codex and Hermes independently present/absent; Hermes is
   absent when its executable or usable catalogue is absent.
3. Resolver: saved and explicit Hermes selections, CLI precedence, unavailable
   saved Hermes agent/model/effort fallbacks, and no-agent failure.
4. Hermes subprocess construction: assert explicit `ollama-cloud`, selected
   model, selected reasoning effort, `--no-tools`, temporary cwd, both timeout
   bindings, prompt delivered off-argv, and no persistent Hermes configuration
   write. Test success, timeout, malformed JSON, non-object JSON, and each
   documented exit code (2/3/4/5) mapping to its distinct error, with a fake
   runner; do not call the cloud service in unit tests.
5. Result parsing: the object is read from **stdout**, not an output file; empty
   stdout on a failing exit is an error, not an empty result; a success response
   reports `input_tokens is None` and `output_tokens is None`, and the worker
   still records the artifact (proving the `or 0` coalescing path).
6. Runaway protection: the pre-call input guard rejects an oversized prompt
   without spawning a subprocess, and the wall-clock bound raises the Hermes
   timeout error. Assert no retry happens on either path.
7. Admin fragment and POST: Hermes appears only when discoverable; its models and
   `low/medium/high` appear; valid selection writes exactly the three existing
   settings; invalid/missing catalogue inputs write nothing; pending restart
   compares Hermes saved selection with active echo correctly.
8. Selected-agent rendering regression: with two agents discovered and the
   non-first one selected, the rendered model and effort `<option>` sets belong
   to the selected agent. This test must fail against the current
   `discovered[0]` template.
9. CLI/daemon: a fake Hermes factory proves both loop and one-shot selection use
   the resolved Hermes provider; the loop commits exact `llm.active.*` values and
   one-shot does not alter them.
10. Preserve every existing Codex registry, admin, and daemon test.

## Verification and delivery gates

Use the repository virtualenv and DB convention:

```bash
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test \
PYTHONPATH="$PWD/src" .venv/bin/pytest -q
.venv/bin/ruff check src tests
PYTHONPATH="$PWD/src" .venv/bin/python -m compileall -q src tests
git diff --check
```

Perform one safe local smoke probe only after unit tests prove subprocess
construction. It may use a tiny synthetic prompt/schema and the chosen Hermes
Ollama Cloud model, but it must run with the final constrained invocation and
must not print sensitive prompt/output content. If credentials, provider access,
or structured output cannot be proven live, keep the test suite result separate
from the live verdict and say `INCONCLUSIVE` rather than fabricating a pass.

Before the final report, audit every requirement in this goal against current
files and command output. Report exact changed files, selected live Hermes
interface, Hermes/Ollama catalogue source and freshness behavior, test results,
safe-smoke verdict, and both initial/final `git status --short`. Do not push,
merge, change branches, or commit unrelated pre-existing work. A local commit of
only the implementation is allowed only after the user explicitly approves it.
