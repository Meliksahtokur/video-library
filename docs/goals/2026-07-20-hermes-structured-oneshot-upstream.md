# Goal: Hermes CLI structured one-shot mode for safe external LLM adapters

Target repository: `/home/melik/.hermes/hermes-agent`  
Target upstream: `https://github.com/NousResearch/hermes-agent.git`  
Baseline observed: `main` at `3e23c502` (Hermes Agent v0.18.2 / 2026.7.7.2)  
This document is an upstream Hermes task. It is **not** an instruction to edit
`/home/melik/video-library` yet.

## Objective

Add a documented, non-interactive, process-local **structured one-shot** CLI
surface to Hermes. It must let an external application make one constrained
completion with an explicitly pinned provider, model, reasoning effort, JSON
schema, and zero tool surface — without mutating `~/.hermes/config.yaml`.

The immediate consumer is Video Library's future `HermesLlmProvider` using
Ollama Cloud. The upstream interface must be generally useful rather than
hard-coded to Video Library or `ollama-cloud`.

## Why this exists

The installed Hermes CLI already accepts explicit model/provider selection for
chat, but it has no per-invocation reasoning flag and exposes no schema-output
flag. Its in-process `PluginLlm.complete_structured(...)` can produce native
schema-constrained output, but an application cannot safely use that private
Python path as a subprocess adapter: it risks loading the broad agent runtime,
tools, skills, MCP configuration, and user-session behavior.

An external batch worker needs one reliable process boundary, not an interactive
agent session. Its input can be untrusted and much too large for argv. A prompt
such as “return JSON” is not a structured-output contract.

## Required user-facing interface

Extend the existing global one-shot mode (`hermes -z` / `--oneshot`) and preserve
all existing behavior when the new flags are absent.

The following invocation must be supported (final spelling may differ only when
required to preserve established Hermes naming conventions; document any change):

```bash
hermes --oneshot --provider ollama-cloud --model deepseek-v4-flash \
  --reasoning-effort high \
  --json-schema /absolute/path/output-schema.json \
  --prompt-file /absolute/path/prompt.txt \
  --no-tools
```

Required semantics:

1. **Provider and model are explicit per invocation.** `--provider` and
   `--model` continue using Hermes's existing resolution/authentication path;
   explicit values win over config defaults. No provider/model choice is written
   to config, session history, aliases, or model-picker state.
2. **`--reasoning-effort LEVEL` is per invocation.** It accepts Hermes's existing
   validated reasoning vocabulary (`none`, `minimal`, `low`, `medium`, `high`,
   `xhigh`, `max`, `ultra`) and uses the existing parser/normalization semantics.
   It wins over model-specific and global config reasoning values for this process
   only. Invalid input is an argparse-style nonzero error before any provider
   request. It must not edit config or need an environment-variable workaround.
3. **`--json-schema PATH` is native structured output.** The file contains a
   JSON object schema. Hermes must use its supported structured-completion path
   (currently `PluginLlm.complete_structured(..., json_schema=..., strict=...)`
   or an equivalent public core) so the outgoing provider request includes the
   native JSON-schema response format where supported and the returned result is
   locally schema-validated. Do not implement this feature by merely appending
   the schema to a prompt, stripping Markdown fences, or regex-parsing output.
4. **Output contract.** With `--json-schema`, stdout contains exactly one UTF-8
   JSON object and nothing else. Diagnostics, warnings, progress, errors, and
   stack traces go to stderr. A valid JSON value that is not an object, invalid
   schema-file JSON, a non-object schema, a provider refusal/non-JSON response,
   or schema validation failure exits nonzero and produces no partial JSON on
   stdout. Existing `-z` output remains backward-compatible when the flag is
   absent.
5. **Large/untrusted prompt input.** Add `--prompt-file PATH`, with `-` meaning
   stdin. It is mutually exclusive with a positional/`-z` prompt value. Read as
   UTF-8 with a bounded, documented error for unreadable/invalid input; never
   echo prompt content in errors. This avoids process argv leaks and supports
   large transcript input.
6. **`--no-tools` is a hard execution boundary.** It disables all callable tools
   and their schemas: built-in shell/browser/computer tools, MCP servers, skills,
   plugins that expose tools, hooks, delegation, and any dynamically discovered
   toolset. It must not silently downgrade to “default tools enabled.”
   `--no-tools` is compatible with explicit provider/model/authentication and
   must not require `--safe-mode` or `--ignore-user-config`; those modes have
   broader semantics and may remove required provider setup. It must be possible
   to prove a zero-tool request through a unit-test seam.
7. **No session behavior.** Structured one-shot mode creates no resumable chat
   session, does not restore cwd, and does not persist conversation turns. It is
   one request and one response. It must not invoke an interactive TUI or agent
   loop.
8. **No config mutation.** The full success and failure paths leave the bytes and
   mtime of `~/.hermes/config.yaml` unchanged. They do not create/update model
   aliases, provider caches, MCP/skill settings, session files, or auth files.
   Normal read-only credential access remains permitted.

## Scope and design constraints

- Do not add Video Library code or a Video Library dependency.
- Do not make this feature Ollama-specific. The CLI accepts any Hermes-supported
  provider/model; provider capability errors must be explicit and safe.
- Do not weaken provider authentication, auth-file permissions, secret redaction,
  or the existing regular chat interface.
- Do not use a child process that rewrites and restores configuration. Signal or
  crash behavior makes that approach unsafe.
- Do not expose or document private `PluginLlm` import paths as the external API.
  Factor a narrow internal/public core helper if required; the CLI remains the
  supported application boundary.
- Preserve current `hermes chat`, regular `hermes -z`, profile, gateway, and
  model-picker semantics when none of these new flags are selected.
- Keep the implementation English-only, typed, and consistent with the existing
  codebase. Follow `/home/melik/.hermes/hermes-agent/AGENTS.md` completely before
  editing.

## Required reconnaissance

Before changing code, read and trace the current versions of:

- `AGENTS.md` (especially its test and isolation requirements);
- `hermes_cli/_parser.py`, `hermes_cli/main.py`, and `hermes_cli/oneshot.py`;
- `hermes_constants.py` (`parse_reasoning_effort` and reasoning resolution);
- `agent/plugin_llm.py` (`complete_structured`, response-format construction,
  parser/validation behavior);
- agent initialization/tool registry/skill/MCP startup paths that `-z` currently
  reaches; and
- focused parser, one-shot, PluginLlm, provider, and security tests.

State the exact current call graph in your implementation notes before choosing
the insertion point. The primary design objective is to avoid starting the broad
agent/tool runtime when `--json-schema --no-tools` is requested, while reusing
Hermes's real provider and auth resolution rather than duplicating it.

## Implementation plan

1. **Parser and validation**

   Add flags to the canonical parser so they work both in the documented
   `hermes --oneshot ...` form and any existing equivalent one-shot form.
   Define mutual-exclusion and clear errors for prompt source, invalid reasoning,
   schema path, and incompatible mode combinations. Update `--help` text with
   security and output semantics.

2. **Invocation-scoped settings object**

   Introduce a narrow immutable request/options object carrying explicit model,
   provider, reasoning override, schema, prompt source, and tool policy. Thread
   it through the one-shot path; do not alter process-global `CLI_CONFIG` or
   write configuration. Preserve existing config fallback when a field was not
   provided.

3. **Structured completion core**

   Extract or expose only the minimum safe core needed to invoke Hermes's real
   provider transport with the selected model/provider/reasoning and JSON schema.
   It must return a parsed, schema-validated object. Keep tool construction,
   skill discovery, MCP connection/startup, shell/browser tool registration,
   hooks, memory, and session persistence outside this path. Ensure provider
   errors are classified/redacted without leaking request text or credentials.

4. **Output discipline**

   Make a single serializer responsible for stdout in structured mode. It emits
   compact or stable JSON exactly once after validation. Route all status output
   to stderr; test this at the file-descriptor boundary, not only by return value.

5. **Tool isolation**

   Implement `--no-tools` as an explicit allow-list of zero tools at the earliest
   common initialization point. Prove no tool schema reaches the provider request
   and no MCP/skill/plugin/hook initialization happens. Do not rely on an empty
   comma-separated CLI argument whose behavior can regress silently.

6. **Documentation**

   Add concise user documentation and a changelog/release-note entry following
   current Hermes conventions. Include the safe external-adapter example above,
   stdin usage, the no-tools guarantee, supported failure behavior, and the fact
   that provider/model/auth configuration is read but never persisted by this
   command.

## Required tests

No live provider/network calls in automated tests. Use existing test fixtures,
mocks, and subprocess-isolation conventions.

1. Parser tests: all new flags, valid full reasoning vocabulary, invalid values,
   prompt-vs-file mutual exclusion, `-` stdin selection, and backward-compatible
   old one-shot parsing.
2. Reasoning tests: explicit invocation value overrides global and per-model
   configuration for the constructed provider request; absence preserves old
   precedence; config file is never written in success, validation error, timeout,
   and provider-error paths.
3. Structured-output tests: schema file loads; outgoing request includes native
   `response_format`/schema; valid object emits only JSON stdout; malformed schema,
   invalid JSON, scalar/list JSON, provider error, and schema mismatch all fail
   safely with stderr-only diagnostics.
4. Prompt-input tests: a multi-line UTF-8 prompt is delivered exactly once from a
   file and stdin; it is not placed in argv/log/error output; unreadable/invalid
   input fails before provider creation.
5. Tool-boundary tests: `--no-tools` yields an empty tools/schema payload and
   asserts no MCP startup, skill loading, plugin tool registration, hook execution,
   shell/browser initialization, delegation, session write, or cwd restoration.
   Repeat with hostile user config entries to prove they are not activated.
6. Provider/model tests: explicit provider/model are passed to the existing
   resolver and do not update defaults; unsupported capability errors are clear;
   no fallback provider is tried unless an already-documented explicit fallback
   policy is requested (it is not for this command).
7. Regression tests: existing ordinary chat and plain `-z` behavior remain green.

## Verification gates

Use Hermes's required runner, not bare pytest:

```bash
cd /home/melik/.hermes/hermes-agent
scripts/run_tests.sh tests/hermes_cli/<focused tests> tests/agent/<focused tests>
scripts/run_tests.sh <the smallest relevant regression bundle>
ruff check <changed Python paths>
git diff --check
```

Follow `AGENTS.md` if it prescribes more exact commands or a different lint path.
Run a final CLI smoke test only with a mocked/local provider fixture, not a live
credential or Ollama Cloud call. Its observable proof must include: one JSON
object on stdout, zero tools, explicit provider/model/reasoning received by the
mock, and no config-file mutation.

## Git and handoff rules

- Start from the verified Hermes `main` baseline in an isolated worktree and a
  dedicated branch, e.g. `agent/structured-oneshot-cli`. Do not modify the shared
  `/home/melik/.hermes/hermes-agent` checkout.
- Keep all Video Library files untouched; its follow-up integration is a separate
  goal after this CLI feature is merged/released or otherwise locally available.
- Do not push, open a PR, merge, update Hermes, or change global Hermes
  configuration without explicit user approval.
- Before handoff, report the exact worktree path, branch, baseline and final SHA,
  changed files, test commands/results, and a requirement-by-requirement verdict.
  Mark any unproven live-provider behavior `INCONCLUSIVE`, never `PASS`.
