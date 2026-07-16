# ADR-0007: Execution model and interface surface

- Status: **Accepted**
- Date: 2026-07-16

## Context

Three related questions had to be settled before writing the engine:

1. How is the engine run — manually, on a schedule, or as a long-lived service?
2. How does anything else connect to it?
3. If a channel publishes a video, how do we pick it up "instantly"?

## Decision — trigger-first

**The primary execution path is an explicit trigger.** Every other mode of
running the engine is a different *caller* of that same trigger, not a
different program:

```text
user       -> video-library ingest --playlist X   \
cron       -> video-library watch --channels       > same ingest path
systemd    -> video-library ingest --playlist X   /
WebSub     -> POST /hooks/websub (deferred)      /
```

Consequences:

- The scheduled/background branch is **secondary and costs zero new code**. The
  scheduler already exists in the operating system (cron, systemd timer, or
  `pg_cron`). No daemon, no helper binary, no second language — see ADR-0006 for
  why a scheduler helper cannot be a separate language anyway.
- A long-lived process is only justified by sub-minute latency requirements,
  expensive in-memory state, or inbound push. We have none of the first two;
  the third is addressed below.

## Decision — new-video pickup: RSS polling, not WebSub

YouTube supports genuine push via WebSub/PubSubHubbub: subscribe to a channel's
Atom feed at the hub and YouTube POSTs to a callback URL within seconds of
publication. It is the only true "instant" mechanism, and it is **deferred**.

| | WebSub | RSS + cron |
|---|---|---|
| Latency | seconds | poll interval (10–15 min) |
| Requires inbound HTTPS | yes (a free tunnel satisfies this) | no |
| API key / quota | no | no |
| Still needs cron | **yes** (lease renewal, ~5 days) | yes |
| Ban surface | — | static feed, not the InnerTube surface |
| Extra infrastructure | tunnel + HMAC verification | **none** |
| Monetary cost | none | none |

Rationale for deferring WebSub. The decision is **effort versus benefit, not
feasibility** — WebSub is available to us:

- Inbound HTTPS is not a blocker. The egress is residential/mobile (AS16135,
  probably CGNAT), so there is no inbound connectivity by default, but a free
  tunnel (e.g. Cloudflare Tunnel) resolves that. Neither option costs money;
  cron is part of the operating system.
- WebSub does not remove the cron; subscription leases expire and must be
  renewed on a schedule. It *adds* a tunnel and HMAC signature verification on
  top of the cron it fails to eliminate. That is its real price.
- Duplicate-notification noise is **not** an argument against it: WebSub fires
  on metadata edits as well as publication, but an edited video hashes to the
  same input and idempotency skips it. The core invariant already covers this.
- **The latency has no user value.** The product is: acquire captions, have an
  LLM summarize, the user reads summaries. Learning about a video 30 seconds
  versus 15 minutes after upload changes nothing; the LLM stage alone takes
  ~20 seconds. This is a library, not a trading system.

So WebSub buys seconds of latency in exchange for a tunnel and signature
verification. Today that trade is not worth making. It becomes worth
reconsidering if a use case appears where freshness has real value.

Chosen mechanism: poll `https://www.youtube.com/feeds/videos.xml?channel_id=…`
on a cron. No API key, no quota, returns the ~15 most recent videos.

Correctness guard: the RSS feed is truncated at ~15 entries, so a burst could
in principle be missed. The mitigation already exists — a periodic **full
reconcile** (e.g. daily) over the tracked playlists/channels, which is safe and
cheap precisely because idempotency is a core invariant: re-scan skips existing
entries and reports. RSS provides freshness; reconcile provides correctness.

WebSub is not rejected, only deferred, and the door is deliberately kept open.
If a public endpoint ever exists, the callback becomes a fourth caller of the
same trigger and the core is untouched — which is precisely why deferring the
decision costs nothing.

## Decision — interface surface: HTTP API and MCP, one contract

Both are provided. They are **transports over one operation set**, defined once:

```text
core operations (defined once):
    ingest · status · get_summary · search · propose_taxonomy
        |
        +-- HTTP (FastAPI)  -- programmatic / integration
        +-- MCP             -- agent access
```

As already recorded in `docs/acquisition-and-scale-strategy.md` §6, *MCP is a
tool contract, not an access provider* — it solves neither scale nor blocking.
It is a second façade over the same functions.

The risk being guarded against is drift between the two surfaces. Therefore:
define the operation set once in the core; both façades stay thin and call the
same functions. Neither façade may contain business logic.

Where and how the engine will be consumed is deliberately left open — the
contract is fixed now, the use cases are discovered later. A sound contract
makes that discovery cheap.

## Consequences

- Ship the CLI trigger path first; cron/systemd usage requires no further work.
- Do not build a daemon, a scheduler service, or a helper binary.
- The RSS watcher is a normal core code path (it diffs against state), not an
  external tool.
- Keep the HTTP and MCP façades free of logic so they cannot diverge.

## References

- ADR-0006 (core/tool boundary; why a scheduler helper stays in the core language)
- `docs/acquisition-and-scale-strategy.md` §6 (MCP is a contract), §7 (scale plan)
