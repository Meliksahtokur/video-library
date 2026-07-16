# Portfolio and Product Quality Standard

Although this project is a personal tool, on a public profile it has to read as
serious engineering. A "working demo" is not enough on its own; the evidence
behind the decisions and trade-offs has to be visible.

## Mandatory quality surfaces

- A canonical [SPEC](../SPEC.md) and current ADRs.
- One-command local setup and a sample `.env.example`.
- Migrations and a demo seed.
- Unit/integration tests that need no external network.
- Separate, opt-in live provider contract tests.
- A transcript acquisition benchmark report.
- CI: format, lint, type check, test, migration smoke.
- Structured logs and a simple metrics/health endpoint.
- An architecture diagram, a screenshot and a short demo.
- A licence and third-party attribution.
- A security note covering secret/cookie/transcript leakage.

## Public demo data

The repository contains no real personal playlist and no full third-party
transcripts. For the demo, use:

- permitted/short fixture texts;
- synthetic transcript segments;
- video IDs/URLs and measurement metadata only;
- hashed/redacted error samples where needed.

## Engineering signals

What the portfolio should specifically show:

1. Provider adapter and failover design.
2. Postgres idempotency/lease tests.
3. LLM cache savings via the transcript hash.
4. Taxonomy allowlist plus proposal governance.
5. The 30-video benchmark and the provider selection ADR.
6. The 100/1,000/10,000 scale tiers.
7. Honest scoping of the private/Watch Later problem: the browser companion is
   designed and deferred, not built speculatively (ADR-0004).
8. A vector decision made on measurement, after a full-text baseline.

## Release gate

Before a public remote is created:

- the worktree is clean;
- CI is green locally;
- the sample config contains no secret;
- the licences in the research reports are verified;
- the README has a quick start and a demo GIF/screenshot;
- known limitations are listed honestly;
- unofficial YouTube access is not presented as if it were the official API.
