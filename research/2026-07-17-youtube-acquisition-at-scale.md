---
title: YouTube subtitle acquisition at scale — block mechanics and options (2026)
date: 2026-07-17
type: research
status: draft
tags: [youtube, rate-limiting, ip-block, proxies, po-token, cookies, yt-dlp, youtube-transcript-api, data-api-v3, scaling, bottleneck]
related: [ADR-0002, research/equivalent-projects/10-hosted-api-and-10000-videos.md]
---

# YouTube subtitle acquisition at scale — block mechanics and options (2026)

- Research date: 2026-07-17
- Method: desk research only. **No YouTube request was issued** — the working IP
  is currently blocked and probing would deepen it.
- Every external claim below is tagged `[measured]`, `[vendor claim]`,
  `[community report]`, or `[docs]`, with a URL and a date.

## Executive summary — the answer first

**There is no clean way to acquire ~10,000 transcripts from one residential IP.**
Not "hard" — the shape of the limit makes it structurally impossible to reach that
number on a single IP within any useful time window, and no amount of pacing,
fingerprinting, browser automation, or client switching changes that. The counter
that blocks us is attached to the **IP**, and the only inputs that move it are
*how many requests that IP has made* and *what reputation that IP already
carries*. Everything else is a second-order effect.

Consequences that follow directly:

1. **The official YouTube Data API cannot solve this.** `captions.download`
   requires OAuth as the video owner. This is confirmed still true in 2026
   `[docs]`. It is an access-control decision, not a quota problem — no budget
   makes it work for third-party videos. Ruling it out is free information: stop
   reserving hope for it.
2. **Rotating residential proxies are the only technique that addresses the
   actual mechanism**, because they are the only one that changes the IP. This is
   the `youtube-transcript-api` maintainer's own position as of 2026-05
   `[community report]`.
3. **For a ~10k personal backlog, a hosted API is currently cheaper than
   self-managed proxies** and carries less operational surface. Supadata's Mega
   tier is $47 for 30,000 credits at 1 credit/transcript `[vendor claim]`,
   versus an estimated $26–180 of Webshare residential bandwidth whose true cost
   depends on a number we have never measured.
4. **Our own single most important unknown is bytes-per-transcript**, and it is
   cheap to measure without touching YouTube.

The honest framing for a portfolio piece: this is not a bug to be engineered
around. It is a rate limit working as designed, and the defensible engineering
response is to *price* it, not to *defeat* it.

## Measured evidence — ours

Recorded here because it is the only measurement in this document that we
control end to end.

| Observation | Value | Date/time (local) |
|---|---|---|
| Transcripts fetched successfully | 21 | 2026-07-17 01:33:59 – 01:37:29 |
| Elapsed for those 21 | ≈3.5 min | — |
| Pacing | ~10 s apart, jittered 4–8 s | — |
| Video 22 | `IpBlocked` raised by `youtube_transcript_api` | 01:37:29 |
| Still blocked | yes, direct library call bypassing project code | 08:24 (+6h47m) |
| Cookies / proxy / account / login | none — fully anonymous | — |
| yt-dlp fallback (`youtube:client=tv`) | never fired live | — |
| Library version | `youtube-transcript-api` 1.2.4 | — |
| Origin | Turkish residential IP | — |

`[measured]` — all of the above.

### The prior-day traffic is part of this measurement

The Phase 0B spike ran on 2026-07-16 19:55–20:03 UTC and issued **60 adapter
jobs** (30 via `youtube-transcript-api` + 30 via `yt-dlp`, both providers called
independently for comparison), with 100% success and no block
(`research/2026-07-16-transcript-spike-results.md`) `[measured]`.

The block on 2026-07-17 therefore did not arrive at "video 21". It arrived after
roughly **81 caption fetches from the same IP inside about 30 hours**, and
`yt-dlp` pulls more per video than captions require (~4+ requests vs ~2, per
ADR-0002) `[measured]`, so the true request count against that IP is materially
higher than 81.

**This reframes the problem, and it is a hypothesis, not a finding:** "21 videos
before a block" may be an artifact of a counter that was already most of the way
consumed. The ceiling for a *cold* IP is unknown to us and could be
substantially higher. This is testable and it is the first thing worth testing —
see the recommended spike. Do not carry "21" forward as a design constant; it is
one sample from a dirty starting state.

## 1. Mechanism — what actually triggers the block

### What is verified

The endpoint in question is `GET https://www.youtube.com/api/timedtext`. The
`youtube-transcript-api` flow is: watch HTML → `INNERTUBE_API_KEY` → POST
`youtubei/v1/player` → `captionTracks[].baseUrl` → GET `timedtext`
(`research/equivalent-projects/08-youtube-transcript-api.md`, source-verified)
`[measured]`.

The library raises `IpBlocked` specifically when `timedtext` returns **HTTP 429**.
This behaviour was added deliberately in v1.1.1 by the maintainer, in response to
YouTube tightening limits on that endpoint in mid-2025 `[docs]`
(https://github.com/jdepoix/youtube-transcript-api/issues/467, 2025-07-02). So
our `IpBlocked` is a 429 on `timedtext` and nothing more exotic.

There is a documented **asymmetry between the two endpoints**
`[community report]`
(https://github.com/hallelx2/youtube-transcript-ts/issues/1, 2026-04-13):

- `POST youtubei/v1/player` — rarely blocked; it is YouTube's own internal client
  API and blocking it would break legitimate clients.
- `GET api/timedtext` — heavily blocked, because it has essentially no organic
  browser traffic (a browser only hits it when a user clicks CC, and the signed
  URLs are short-lived).

That asymmetry explains why `list()` frequently works when `fetch()` fails, and
it tells us the enforcement is targeted at the caption endpoint specifically
rather than at YouTube access in general.

### What is claimed but not verified

A 2026-05 diagnostic guide separates three failure modes that produce an
identical 429 `[community report]`
(https://skipthewatch.com/blog/youtube-transcript-rate-limit, 2026-05-14):

1. **Volume throttling** from a non-flagged IP — temporary, responds to delays.
2. **Cloud/datacenter ASN blacklisting** — reputation-based, fires on request #1,
   completely indifferent to request rate.
3. **Persistent IP ban** from prior aggressive use — fires on request #1, delays
   do nothing.

Our case is a residential IP that worked for 21 requests and then stopped, which
maps to (1). But the same source notes 429s "on the first request from a
non-cloud residential IP after high-volume prior use" — i.e. (1) can degrade into
(3). Our 6h47m persistence is more consistent with (3) than with a short
throttle.

**We have not verified the mechanism and should not claim one.** What we can say
precisely:

- The block is keyed to the IP. Verified by our own direct library call at 08:24
  bypassing all project code `[measured]` — it is not our code, our session, or
  our library state.
- It is not a fingerprint block. Same conclusion, same evidence.
- It survived 6h47m of complete inactivity `[measured]`.
- Whether it decays, resets on a fixed schedule, or requires an IP change is
  **unmeasured by us**.

### Duration

- **No official figure exists.** YouTube does not publish thresholds or reset
  times for `timedtext` `[docs]` — the absence is itself the finding.
- 24–48h reset for throttled IPs is the most commonly repeated number
  `[community report]` (skipthewatch 2026-05-14, sourced to GitHub issue #467),
  explicitly labelled anecdotal by its own author with no official confirmation.
- "1–24 hours" is cited by a 2026-04 tool README `[community report]`
  (https://github.com/Avinashvelu03/yt-transcript-pro, 2026-04-21).
- For persistently banned IPs the recovery time is **unknown and potentially
  indefinite** `[community report]` (same source).

The community consensus is not "wait N hours"; it is **"rotate the IP rather than
wait"**, because nobody has a reliable number to wait for.

> **Standing project rule applied:** any blog post quoting a specific
> requests-per-minute threshold invented it. The 2026-05 guide says this in as
> many words `[community report]`. Treat every such number, including any in
> this file, as unmeasured.

## 2. Does CGNAT make this worse?

**Yes, there is real evidence — and it is better evidence than most of this
document, because it is a measurement rather than a forum report.**

Cloudflare published a CGNAT detection study `[measured]`
(https://blog.cloudflare.com/detecting-cgn-to-reduce-collateral-damage/,
2025-10-29). The relevant findings, from their own CDN telemetry:

- A single IPv4 address may today represent hundreds or thousands of users.
- **CGNAT IPs are rate limited three times more often than non-CGNAT IPs** —
  despite bot scores indicating their traffic is *more* likely human (median bot
  rate 4.8% CGNAT vs 4.7% non-CGNAT; mean 7% vs 13.1%).
- Their stated cause: many users share the public IP, so legitimate traffic gets
  swept into IP-based mitigation aimed at someone else.
- The problem is long-recognised in IETF RFC 6269 and RFC 7021, both of which
  note that blocklisting and rate-limiting assume a 1:1 IP-to-user relationship
  that CGNAT breaks.

**The honest limits of this evidence:**

- It measures **Cloudflare's** systems, not YouTube's. YouTube is not a
  Cloudflare customer. The mechanism (per-IP counters + address sharing =
  collateral damage) is general and applies to any IP-keyed limiter, but the 3×
  figure is *not* transferable to YouTube.
- We have **not verified** that the user's connection is actually behind CGNAT.
  Turkish ISPs commonly deploy it, but "commonly" is not "this one".

**So the correct statement is:** if the connection is behind CGNAT, the per-IP
budget is shared with strangers, our effective share is some unknown fraction of
the true limit, and it varies with neighbours' behaviour rather than ours. That
would make the ceiling both lower and non-deterministic — which is consistent
with what we observed, but is not evidence *for* it.

**This is cheap to resolve and worth resolving**, because it changes the
diagnosis: a traceroute showing an address in `100.64.0.0/10` (RFC 6598 shared
address space) between the home router hop and the public IP is a strong CGNAT
indicator — this is exactly the method Cloudflare used against 9,000+ RIPE Atlas
probes `[measured]`. It requires no YouTube traffic. See the spike section.

## 3. Empirically safe rate

**There is no known safe requests-per-hour-per-IP.** Every number below is a
community report and they disagree with each other by an order of magnitude,
which is itself the most useful signal in this section.

| Claimed threshold | Source | Type | Date |
|---|---|---|---|
| 429 after "the second or third request" | issue #467 comment | `[community report]` | 2025-07-02 |
| ~30 quick requests, throttle persists for hours | ytextract README | `[community report]` | 2026 (undated) |
| ~250 rapid requests → block for 1–24h | yt-transcript-pro README | `[community report]` | 2026-04-21 |
| ~600 downloads/day then hard wall | yt-dlp issue #16147 | `[community report]` | 2026-03-06 |
| 1 s between calls = "community-consensus starting point" | skipthewatch | `[community report]` | 2026-05-14 |

Our own 21-at-10s-intervals sits inside this spread and does nothing to narrow
it `[measured]`.

The spread is wide because these people are not measuring the same variable.
They are measuring *their own IP's remaining budget on the day they wrote it
down* — different starting reputations, different CGNAT situations, different
prior histories. That is precisely why no stable number exists, and why chasing
one is the wrong move.

**The design conclusion, which does not depend on knowing the number:** our
pacing was already at the conservative end of everything published, and it did
not save us. Slowing down further is not a path to 10,000. If ~10s spacing gets
blocked, then even at a hypothetical zero-block rate, 10,000 videos × 10 s ≈
**28 hours of continuous request traffic from one IP** — an amount of activity
that is itself the thing being detected. The pacing lever is exhausted. This is
what "no clean way from one residential IP" means concretely.

## 4. The official YouTube Data API v3 `captions` endpoint

**Verified: the restriction still holds in 2026. The official API cannot serve
this use case.**

### What it cannot do

`captions.download` requires OAuth 2.0 with scope `youtube.force-ssl` or
`youtubepartner`, **and the authenticated user must have permission to edit the
video** `[docs]` (https://developers.google.com/youtube/v3/docs/captions/download
— "This method is requires the user to have permission to edit the video").

Google's own error table documents the failure `[docs]`
(https://developers.google.com/youtube/v3/docs/errors, revised 2026-06-01):

> `forbidden (403)`: The permissions associated with the request are not
> sufficient to download the caption track. The request might not be properly
> authorized.

Independent 2026 confirmation `[community report]`
(https://www.socialcrawl.dev/blog/youtube-data-api-2026, 2026-06-19):

> If you attempt to download captions for a video you do not own, you receive a
> 403. **This is not a bug you can work around — it is an intentional access
> control.**

And corroborated by a competing 2026 source with an opposite commercial interest
`[vendor claim]` (https://vidnavigator.com/en/blog/bulk-youtube-transcript-guide,
2026-04-17): "requires OAuth on the channel owner's account… only useful for
downloading captions from channels you own".

Note the restriction is not even limited to ownership in practice: a 2025 report
shows a user *with* channel access still receiving 403 because the caption-edit
permission could not be granted to their brand account `[community report]`
(https://stackoverflow.com/questions/79577013, 2025-04-16). The permission model
is narrower than "owner" — it is "caption editor".

### What it can do

Worth keeping, because it is legitimate, quota-metered, and cheap:

| Operation | Quota cost | Auth | Useful to us? |
|---|---|---|---|
| `captions.list` | 50 units | API key sufficient in practice | Yes — caption track metadata (language, `isAutoSynced`, generated vs manual). **No transcript text.** |
| `captions.download` | 200 units | OAuth + edit permission | **No.** 403 for third-party videos. |
| `videos.list` | 1 unit | API key | Yes — title, duration, channel, publish date |
| `playlistItems.list` | 1 unit | API key | Yes — playlist/channel enumeration, 50/page |
| `search.list` | 100 units | API key | Expensive; avoid |

Default quota is **10,000 units/day** `[docs]`. `captions.list` at 50 units means
~200 caption-metadata calls/day — not enough to survey 10k videos quickly, but
`videos.list` and `playlistItems.list` at 1 unit each are effectively free for
our discovery needs.

**Verdict — official API, 2026:** *use it for discovery and metadata; it can
never supply transcript text for third-party videos.* This is a hard structural
boundary, and worth stating plainly in the portfolio: we checked, it is closed,
and we did not pretend otherwise.

## 5. Proxies

### Which types work

| Type | Works against YouTube 2026? | Why |
|---|---|---|
| Datacenter / "Proxy Server" | **No** | ASN-identifiable; YouTube blocks the range |
| Static Residential (ISP) | **No / unreliable** | Fixed IPs get flagged quickly, then behave like datacenter |
| Rotating Residential | **Yes** | Real home IPs, pool large enough to find unburned addresses |
| Mobile | Not researched | Out of scope; no 2026 evidence gathered |

Sources `[community report]` + `[docs]`: the library's own error message states
this distinction verbatim —

> "Please make sure that you have purchased 'Residential' proxies and NOT 'Proxy
> Server' or 'Static Residential'… **The free tier also uses 'Proxy Server' and
> will NOT work!**"
> (https://github.com/jdepoix/youtube-transcript-api/issues/552, 2025-12-28)

Confirmed independently in 2026: Webshare's free tier provides only datacenter
proxies, and the residential endpoint returns `407 Proxy Authentication Required`
on free plans `[community report]`
(https://github.com/jdepoix/youtube-transcript-api/issues/593, 2026-05-02).

### Is Webshare still effective in 2026?

**Yes, per the maintainer, as of 2026-05-02** `[community report]`
(issue #593). Asked directly "are managed services now the de-facto approach?",
jdepoix answered:

> "Using rotating residential proxies (like those offered by Webshare) still is
> the most reliable and cheapest way to retrieve transcripts through
> youtube-transcript-api. If you don't want to faff around with proxies yourself
> you can use a hosted solution like Supadata, but using youtube-transcript-api +
> Webshare will always be cheaper, as hosted solutions will also have to pay for
> proxies in addition to the hosting costs etc."

**Two disclosures that matter for how much weight to give this:**

1. The maintainer's Webshare links carry a **referral code**
   (`referral_code=w0xno53eb50g`), and Webshare and Supadata are both listed
   **sponsors** of the project `[docs]` (README, fetched 2026-07-17). The advice
   is plausibly correct and is also monetised. It is not disinterested.
2. His "always cheaper" claim is **not true at our volume** — see the cost
   comparison below. It holds asymptotically, not at 10k transcripts.

Webshare is not a guaranteed fix either. Multiple 2025–2026 issues show
`RequestBlocked` *despite* correctly configured rotating residential proxies
(#421 2025-05-11, #511 2025-08-12, #552 2025-12-28) `[community report]`. Most
resolve to misconfiguration (wrong tier, deprecated static methods that ignore
the proxy config, wrong credentials), but not all do.

### Cost — Webshare rotating residential, official pricing page

`[vendor claim]` (https://www.webshare.io/residential-proxy, fetched 2026-07-17).
List price is **$7.00/GB**; a 50% promotional rate is currently displayed:

| Volume | Promo $/GB | Monthly |
|---:|---:|---:|
| 1 GB | $3.50 | $3.50 |
| 10 GB | $2.75 | $27.50 |
| 25 GB | $2.60 | $65.00 |
| 50 GB | $2.45 | $122.50 |
| 100 GB | $2.25 | $225.00 |

> **Warning on secondary sources.** Search results surface several GitHub repos
> and blog posts (`lgwk6129/webshare-proxy-pricing`, `bjf220/…`, saasultra, etc.)
> quoting Webshare residential at $1.40/GB, $0.90/GB, or $4.00/GB for the *same
> tiers*. They contradict each other and the official page, and all carry
> affiliate links (`bit.ly/web_share`). **They are SEO spam. Only the vendor's
> own page counts, and only on the day you read it.** Recording this because a
> future reader will hit the same results and should not average them.

### The number we do not have

Cost per transcript = (bytes per transcript) × ($/GB). We know the second factor
and **not the first**.

The `youtube-transcript-api` flow fetches the **full watch page HTML** before it
can reach `timedtext`. Watch-page HTML is large. That fetch, not the caption XML,
almost certainly dominates bandwidth — but *we have never measured it*, and it is
the single number the entire proxy cost model rests on.

The only published figure found is a `[vendor claim]` from a hosted competitor
selling against DIY, i.e. biased to overstate:
"~3–7 MB of proxy traffic per successful retrieval after retries, empty-body
re-tries, and subtitle endpoint fetches" → $0.015–$0.04/transcript at ~$6/GB
(vidnavigator, 2026-04-17).

Applying our own tier pricing to a range of assumptions for 10,000 transcripts:

| Assumed MB/transcript | Total GB | Webshare tier | Cost |
|---:|---:|---|---:|
| 1 MB | 10 GB | 10 GB @ $2.75 | **~$28** |
| 2 MB | 20 GB | 25 GB @ $2.60 | **~$65** |
| 5 MB (vendor claim) | 50 GB | 50 GB @ $2.45 | **~$123** |
| 7 MB (vendor claim, high) | 70 GB | 100 GB @ $2.25 | **~$225** |

**A 10× cost spread driven entirely by one unmeasured number.** This is the
cheapest, highest-leverage measurement available to us, and it needs zero YouTube
traffic to obtain — see the spike.

## 6. Cookies and accounts

**Recommendation: do not use cookies. The risk is real, documented by the
maintainers, and buys us nothing we need.**

### What yt-dlp's own maintainers say

`[docs]` (https://github.com/yt-dlp/yt-dlp/wiki/Extractors, "Exporting YouTube
cookies"):

> "By using your account with yt-dlp, you run the risk of it being banned
> (temporarily or permanently). Be mindful with the request rate and amount of
> downloads you make with an account. Use it only when necessary, or **consider
> using a throwaway account**."

And the scope note that matters most to us:

> "This is **only necessary for content that requires an account to access**,
> such as private playlists, age-restricted videos and members-only content."

Our target content is public videos with public captions. By the maintainers'
own framing, cookies are not indicated for our use case at all.

`youtube-transcript-api`'s error message is blunter `[docs]` (issue #511,
2025-08-12):

> "**(NOT RECOMMENDED)** If you authenticate your requests using cookies, you
> will be able to continue doing requests for a while. However, **YouTube will
> eventually permanently ban the account** that you have used to authenticate
> with! So only do this if you don't mind your account being banned!"

Our review already records that cookie auth in that library is **temporarily
non-functional** per its README
(`research/equivalent-projects/08-youtube-transcript-api.md`) `[measured]`.

### The account-ban risk, quantified as far as it can be

A yt-dlp maintainer's answer to "how much jeopardy?" `[community report]`
(https://github.com/yt-dlp/yt-dlp/issues/15724, 2026-01-28):

- "**Fairly significant risk** that your account will be 'restricted'" — no
  YouTube playback outside the official mobile apps, no yt-dlp downloads.
- Restrictions last "**anywhere from a few hours to a couple months**".
- "**There is no known threshold** for triggering the restriction, and nobody
  knows why some restrictions last longer than others."
- The restriction does not normally reach Gmail/Drive/Docs, but there is "a much,
  much smaller risk that action may be taken against your **entire Google
  account**".
- Permanent bans were reported — and **every reported case was a brand-new
  account created solely for downloading**. "If Google thinks the account was
  created by/for automation, they seem to have no problem permanently banning
  it."

**That last point inverts the standard advice and is the part most people get
wrong.** "Use a throwaway account" is the common recommendation, but a fresh
account used only for automation is the profile that actually attracts permanent
bans. There is no safe account here: the main account risks something valuable,
and the burner is the most likely to be killed outright.

A concrete 2026 case combining both failure modes `[community report]`
(https://github.com/yt-dlp/yt-dlp/issues/16147, 2026-03-06): a user doing
hundreds of downloads/day was walled after ~600, supplied cookies from a newly
registered Google account, and "**the account was quickly banned by Google**" —
and adding `bgutil-ytdlp-pot-provider` did not help. A yt-dlp maintainer's reply:
"If you download a lot… or with a suspicious IP, YouTube is likely to ban you,
**there's nothing we can do**."

Also relevant: yt-dlp's native OAuth login **no longer works** — YouTube killed
it; the wiki now directs users to cookies instead `[docs]` (Extractors wiki).

### Verdict — cookies, 2026

Cookies do not raise the IP ceiling meaningfully (the #16147 case was blocked
*with* them), they add a permanent-ban risk to a Google account, and they are
unnecessary for public captions. **ADR-0002 already forbids cookies as a silent
default; this research supports keeping that closed.** If they are ever revisited
it must be an explicit ADR with the ban risk written into the decision.

## 7. PO tokens / bgutil — and why this matters less to us than expected

**The distinction the task asked about is real, and the answer is favourable:
subtitle fetching largely escapes the PO token regime — but only on the right
client.**

### What the yt-dlp wiki actually says

`[docs]` (https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide, last edited
2026-07-12 — current). There are three PO token contexts, and **`Subs` is one of
them**:

- `GVS` — Google Video Server (media streaming)
- `Player` — InnerTube `player` requests
- `Subs` — **subtitle requests**

So "PO tokens are only for media" is **false**. The enforcement table:

| Client | PO Token required for | Subs affected? |
|---|---|---|
| `web` | Subs, GVS | **Yes** |
| `mweb` | GVS | No |
| `tv` | **Not required** | **No** |
| `android` | GVS or Player | No |
| `ios` | GVS or Player | No |
| `android_vr` | Not required | No |

**Only the `web` client requires a PO token for subtitles.** `tv` requires none
for any context.

Corroborated in yt-dlp source `[docs]`
(`yt_dlp/extractor/youtube/_base.py`, master): `WEB_PO_TOKEN_POLICIES` carries
`'SUBS_PO_TOKEN_POLICY': SubsPoTokenPolicy(required=False)` with the comment
*"In rollout, currently detected via experiment / Premium users DO require a PO
Token for subtitles"* — i.e. subtitle PO tokens on `web` are a **live,
experiment-gated rollout**, not yet universal. Support landed in PR #13234
(2025-05-20). The originating bug report noted: *"This seems to only affect
subtitles extracted with clients that already require a PO token (e.g. `web`).
`ios` and `tv` subs do not seem to be affected"* `[community report]`
(https://github.com/yt-dlp/yt-dlp/issues/13075, 2025-05-02).

Tokens are now **bound to the video ID**, so a new token is needed per video;
manual extraction is deprecated in favour of provider plugins `[docs]`. Lifespan
is reported as ~12 hours to several months — the wiki itself calls this uncertain.

### The finding that bears on ADR-0002

Our stack sits on both sides of this line:

- **`youtube-transcript-api` (our primary)** bootstraps via the **watch page +
  WEB InnerTube client** — the one client where `Subs` PO tokens are being
  enforced. Its `PoTokenRequired` exception on `&exp=xpe` caption URLs
  (`research/equivalent-projects/08-youtube-transcript-api.md`) is exactly this
  rollout reaching us `[measured]`.
- **`yt-dlp` with `youtube:client=tv` (our fallback)** uses a client that
  requires **no PO token in any context**, per the wiki table `[docs]`.

**Hypothesis, explicitly unverified:** our fallback may be *more* block-resistant
than our primary, because the `tv` client's caption path may not carry the
`exp=xpe` PO-token-gated URLs the WEB path does. ADR-0002 chose
`youtube-transcript-api` as primary on **ban surface** grounds (~2 requests/video
vs ~4+) — a request-count argument. If block probability is driven by *which
endpoint variant* is hit rather than by raw request count, that reasoning is
incomplete and the order could be wrong.

**This is a hypothesis and must not be treated as a finding.** Our fallback has
never fired live `[measured]`, so we have zero evidence either way. It is
testable and it is worth testing — but note it costs YouTube requests, so it
ranks *below* the free measurements in the spike ordering.

### Does bgutil help us?

`bgutil-ytdlp-pot-provider` (maintained by a yt-dlp maintainer) and
`yt-dlp-getpot-wpc` generate PO tokens via BotGuard `[docs]`. They solve
**attestation**, not **rate limiting** — a valid PO token proves the request
looks like a genuine client; it does not reset a per-IP counter. The #16147 case
`[community report]` is direct evidence: PO tokens configured correctly, still
blocked.

**Verdict — PO tokens, 2026:** not our bottleneck. Relevant only as a reason to
prefer non-`web` clients, and as a reason our primary provider may be on the
wrong side of a rollout. Installing bgutil would not have saved video 22.

## 8. Browser automation — does it help?

**Mostly no, and the reasoning in the task brief is correct: a browser changes
fingerprint, not IP.** The block is keyed to the IP; a browser on the same
connection presents the same IP and inherits the same exhausted counter. Nothing
found in 2026 sources contradicts this.

Directly on point `[community report]`
(https://skipthewatch.com/blog/youtube-transcript-rate-limit, 2026-05-14):

> "Rotating user-agent strings: YouTube's IP-based detection doesn't care about
> your user-agent header. Changing `User-Agent` from `python-requests/2.x` to a
> Chrome fingerprint doesn't prevent IP-level blocks."

A full browser is a stronger version of the same lever, and the same limit
applies.

### The one caveat that deserves honesty

There is a **different-endpoint** argument that is not the same as the
fingerprint argument, and it should not be dismissed with it.

`ytextract` `[community report]` (https://github.com/Nabil-MEDIOUNI/ytextract,
2026, undated) claims:

> "YouTube rate-limits the `timedtext` endpoint per IP. After ~30 quick requests,
> both `youtube-transcript-api` and `yt-dlp` start returning 429s. The throttle
> persists for hours. `ytextract` uses Playwright to drive YouTube's own 'Show
> transcript' engagement panel, **which is served through a different API path
> that isn't subject to the same per-IP throttle**."

That path is `POST /youtubei/v1/get_transcript` (the engagement panel), verified
to exist as a distinct endpoint `[docs]`
(https://github.com/tombulled/innertube — `getTranscriptEndpoint`). Invidious
adopted it in 2023 for exactly this reason: *"Theoretically, this should reenable
closed captions support on larger instances that would otherwise be rate-limited
by YouTube"* `[community report]`
(https://github.com/iv-org/invidious/pull/4001, 2023-07-23).

**But the 2026 evidence points the other way.** `get_transcript` "has been
returning HTTP 400 since early 2026 because YouTube deprecated the
`/youtubei/v1/get_transcript` endpoint for non-web clients"; the fix was to
migrate *back* to `player` + `timedtext` via the iOS client `[community report]`
(https://github.com/kimtaeyoon83/mcp-server-youtube-transcript/pull/33,
2026-05-12). The endpoint also historically only ever worked for the WEB client
`[community report]` (innertube PR #41, 2022-11-23).

So the "different endpoint" escape hatch is: **real, narrowing, WEB-only, and
now 400-ing for non-web clients as of early 2026.** Whether a genuine Playwright
WEB session still reaches it is unverified by us. The endpoint claim is not the
same as the browser claim.

Additional costs against it: `ytextract` requires a **signed-in session**
(YouTube "serves a degraded UI… to fresh unauthenticated browser sessions"),
which re-imports the entire §6 account-ban risk. It also cannot outrun the IP
limit — a browser at scale is still one IP making thousands of caption requests.

**Verdict — browser automation, 2026:** does not solve the IP wall. Justified
only as ADR-0002's existing user-triggered recovery path for individual problem
videos, which is what the browser companion is already scoped to. Not a bulk
strategy, and adopting it for bulk would trade an IP block for an account ban.

## 9. Hosted transcript APIs — extending `10-hosted-api-and-10000-videos.md`

That file's shortlist (Supadata, TranscriptAPI, SerpAPI, Apify) and its adapter
contract still stand, and its 2026-07-16 update — direct adapters for
personal/small jobs, hosted API or paid proxy for client scale — is unchanged by
this research. **What follows is the missing number: actual pricing at our
volume.**

### Supadata — verified pricing

`[vendor claim]` (https://supadata.ai/pricing, fetched 2026-07-17):

| Plan | Credits/mo | Price | Rate limit | Batch endpoints? |
|---|---:|---:|---|---|
| Free | 100 | $0 | 1/s | No |
| Basic | 300 | $5 | 10/s | No |
| Pro | 3,000 | $17 | 10/s | **Yes** |
| Mega | 30,000 | $47 | 50/s | **Yes** |
| Giga | 300,000 | $297 | 100/s | **Yes** |

**1 transcript = 1 credit.** `/v1/youtube/transcript/batch` is paid-plans-only.
Auto-recharge $10/1,000 credits.

**Therefore 10,000 transcripts = 10,000 credits = the $47 Mega tier, once.**
Credits do not roll over, so this is a single month's spend for a one-off
backlog, then downgrade.

Also worth noting: `1 video, channel or playlist = 1 credit` and `1 list of
channel or playlist videos = 1 credit` — discovery is nearly free, and AI
generation for caption-less videos is 2 credits/minute (an ASR path, which
ADR-0002 keeps opt-in).

### The comparison the maintainer's advice gets wrong at our scale

| Route | 10k transcripts | Confidence |
|---|---:|---|
| Supadata Mega | **$47** | `[vendor claim]`, priced per credit — deterministic |
| Webshare @ 1 MB/transcript | ~$28 | speculative — MB/transcript unmeasured |
| Webshare @ 2 MB/transcript | ~$65 | speculative |
| Webshare @ 5 MB/transcript | ~$123 | speculative |
| Webshare @ 7 MB/transcript | ~$225 | speculative |

jdepoix's "youtube-transcript-api + Webshare will always be cheaper"
`[community report]` is **true asymptotically and false at 10k** unless
bytes-per-transcript is at the very bottom of the range. The hosted price is
*known*; the proxy price is a 10× band around it. And the proxy route additionally
costs: rotation logic, empty-body detection, retry queues, pool-health
monitoring, and the standing obligation to track the upstream issue queue.

**This is the headline cost finding, and it contradicts the advice given by the
library's own maintainer** — who, as noted in §5, is a Webshare referral partner.

Other providers: no re-verification was done for TranscriptAPI, SerpAPI, or
Apify this round; the existing file's notes stand. One 2026 hosted vendor claims
$0.00125/transcript at wholesale `[vendor claim]` (vidnavigator, 2026-04-17) —
recorded, not endorsed; unverified and from a source with an obvious interest.

## 10. What comparable projects do

Drawn from existing reviews in `research/equivalent-projects/` plus 2026 sources.

| Project | Block strategy 2026 | Evidence |
|---|---|---|
| **TubeArchivist** | Long-running scheduler + yt-dlp, spread over time; downloads media, so its economics differ entirely. Has lived with rate limits for years by never bursting. | `15-tubearchivist.md` |
| **yt-fts** | **Abandoned.** Shipped a `diagnose` subcommand specifically for 403/block problems; defaulted to 8 parallel jobs and normalised cookies — both of which we reject. | `13-yt-fts.md` |
| **tldw_server** | See `12-tldw-server.md`; no new 2026 block evidence gathered. | — |
| **yt-transcript-pro** | v2 cascades **four backends** (`watch` HTML scrape → yt-dlp with 7-client rotation → `youtube-transcript-api`), claiming each hits a different YouTube surface with independent rate-limit heuristics. | `[community report]` 2026-04-21 |
| **Hosted vendors** | Universally: rotating residential proxies + retries, sold as a service. | `[vendor claim]` |

**The pattern across all of them:** nobody has solved this. They either accept a
slow trickle (TubeArchivist), got abandoned (yt-fts), rotate surfaces hoping the
counters are independent (yt-transcript-pro), or pay for IPs (everyone
commercial). **The absence of a clever technique across this entire field is
itself strong evidence that no clever technique exists.**

The `yt-transcript-pro` multi-backend claim is the only novel idea here and is
**unverified** — "empirically verified on cloud IPs" is a README assertion with no
published data, and the claim that each backend has an independent rate-limit
pool contradicts the per-IP model everything else supports. Interesting; not
actionable on this evidence.

## Comparison table — all options

| Option | Solves the IP wall? | Cost (10k) | Risk | 2026 verdict |
|---|---|---:|---|---|
| Slower pacing, one residential IP | **No** | $0 | none | Lever exhausted — 10s spacing already failed; 10k ≈ 28h of traffic regardless |
| Wait out the block | Partially | $0 | none | No known duration; community says rotate, don't wait |
| Official Data API `captions.download` | **No** | n/a | none | **Structurally closed** — OAuth-as-owner, 403 for third-party `[docs]` |
| Official Data API (list/metadata) | n/a | free-ish | none | **Adopt** for discovery; 10k units/day; never yields text |
| Datacenter proxies | **No** | low | ToS | ASN-blocked; do not bother |
| Static residential proxies | **No** | mid | ToS | Flagged quickly; library explicitly warns against |
| **Rotating residential (Webshare)** | **Yes** | **$28–225** (10× unknown) | ToS; ops burden | Viable; cost genuinely unknown until MB/transcript is measured |
| **Hosted API (Supadata Mega)** | **Yes** | **$47** | ToS delegated; vendor dep. | **Cheapest known-price route; recommended** |
| Cookies / account auth | **No** | $0 | **Account ban, incl. permanent** | Reject — no ceiling gain, real loss `[docs]` |
| PO tokens / bgutil | **No** | $0 | none | Wrong layer — solves attestation, not rate limit |
| Browser automation (bulk) | **No** | dev time | account ban if signed in | Reject for bulk; keep as per-video recovery only |
| `get_transcript` engagement panel | Unclear | dev time | account ban (needs login) | Narrowing — 400s for non-web clients since early 2026 |
| Multi-backend cascade | Unverified | dev time | ToS | Interesting; contradicts per-IP model; no data |

## Honest trade-offs

**Legal / ToS.** Every option in the "works" column except the official API
violates YouTube's Terms of Service. Hosted APIs do not remove this — they
relocate it to a vendor who is doing the same thing at scale and taking payment
for it. ADR-0002 chose option A knowingly; nothing here reopens that, but nothing
here launders it either. A hosted API is a *convenience* purchase, not a
*legitimacy* purchase, and the portfolio should not imply otherwise.

**Account risk.** Only cookie-based options carry it. That is a good reason to
keep them closed — the downside (permanent Google account ban, per §6) is
severe, poorly bounded, and buys no throughput.

**Vendor dependency.** Supadata at $47 is the cheapest known price *today*. Every
hosted vendor here is a startup reselling proxy access; pricing and existence are
both unguaranteed. The existing adapter contract in
`10-hosted-api-and-10000-videos.md` is what makes this survivable — a vendor
payload must never become our schema.

**What we are not saying.** We are not saying 10k from one residential IP is
impossible. We are saying we have found no evidence anyone has done it, the
mechanism is IP-keyed, and the cost of finding out the hard way is a
progressively more burned home IP. **"Possible, at this cost" — and the cost is
your household's YouTube access, degrading unpredictably, for an unknown
duration.** That is a bad trade against $47.

## Open unknowns

Ordered by (value × cheapness):

1. **Bytes per transcript through the `youtube-transcript-api` flow.** Drives a
   10× swing in proxy cost. **Requires no YouTube traffic** — instrument the
   HTTP session against saved fixtures or measure response sizes already
   observed. *Highest leverage item in this document.*
2. **Is the connection behind CGNAT?** Determines whether the per-IP budget is
   shared with strangers. **Requires no YouTube traffic** — traceroute for
   `100.64.0.0/10` between the router hop and the public IP.
3. **What is the ceiling from a genuinely cold IP?** Our 21 followed ~60 prior
   jobs. The real number is unknown and may be much higher.
4. **Does the block decay, or does it require an IP change?** Unmeasured. A
   single probe per day would answer it, at the cost of possibly extending it.
5. **Does `yt-dlp` `client=tv` survive when `youtube-transcript-api` is blocked?**
   Tests the §7 hypothesis and would validate or refute ADR-0002's provider
   order. Costs YouTube requests.
6. **Actual bytes and success rate through a rotating residential proxy.**
   Only answerable by buying the smallest Webshare tier (~$3.50).
7. **Does the `get_transcript` engagement-panel path still work for a real WEB
   session in 2026?** Would settle §8's caveat.
8. **Supadata's real behaviour** — failed-video billing, timestamp integrity,
   retention, export terms. The existing benchmark checklist in
   `10-hosted-api-and-10000-videos.md` §"Areas not to be decided without a
   benchmark" already specifies this and should be run, not rewritten.

## Recommended next spike

**Phase 0C — measure before spending, and do not touch YouTube first.**

**Step 1 — free measurements, zero YouTube requests, do these now:**

- (a) Instrument the `youtube-transcript-api` HTTP session to record bytes per
  request/response and total per transcript. Run against fixtures or a local
  replay — **no live calls**. Output: MB/transcript, which collapses the $28–225
  band to a number.
- (b) Traceroute to the public IP; look for `100.64.0.0/10` between the router
  hop and the public address. Output: CGNAT yes/no.
- (c) Record the IP-block clearance time by observation, not probing — note when
  ordinary browser YouTube use is unimpeded. Cheap, approximate, no added
  requests.

**Step 2 — decision gate, no code:**

With (a) in hand, compare the honest Webshare cost against Supadata's $47. Given
the current evidence I expect the hosted API to win on total cost *and*
operational surface for a one-off 10k backlog, but the gate should be decided by
the measurement, not by this expectation.

**Step 3 — the cheapest real test, ~$3.50:**

Buy the 1 GB Webshare rotating **Residential** tier (not Static, not Proxy
Server, not free — see §5) and run the **existing frozen 30-video fixture**
through `WebshareProxyConfig` with `retries_when_blocked`. This reuses the Phase
0B harness and thresholds unchanged, so results are directly comparable to
`2026-07-16-transcript-spike-results.md`. Measure: success rate, real bytes
consumed, `RequestBlocked` rate, p50/p95. That validates (a) against reality for
the price of a coffee.

**Step 4 — hosted comparison, free tier:**

Supadata's free tier is 100 credits. Run the same 30-video fixture through it and
apply the benchmark checklist already written in
`10-hosted-api-and-10000-videos.md`. Compare `transcript_hash` for equivalence
against the Phase 0B results — the fixture makes this a real equivalence test,
not a vibes test.

**Explicitly deferred:** yt-dlp `client=tv` block-resistance (step 5, only if
steps 1–4 leave the provider-order question live); the engagement-panel path;
multi-backend cascade. All cost YouTube requests against an IP we should be
letting cool.

**What this spike must not do:** probe the currently blocked IP to "see if it's
back". Every probe against a blocked IP is a request that may extend the block,
and the information gained is worth less than the cost.

## Sources

Primary / `[docs]`:

- https://developers.google.com/youtube/v3/docs/captions/download
- https://developers.google.com/youtube/v3/docs/errors (revised 2026-06-01)
- https://developers.google.com/youtube/v3/guides/implementation/captions
- https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide (edited 2026-07-12)
- https://github.com/yt-dlp/yt-dlp/wiki/Extractors
- https://github.com/yt-dlp/yt-dlp/wiki/FAQ
- `yt_dlp/extractor/youtube/_base.py` (master) — `SubsPoTokenPolicy`
- https://github.com/jdepoix/youtube-transcript-api (README; v1.2.4, 2026-01-29)
- https://www.webshare.io/residential-proxy (fetched 2026-07-17)
- https://supadata.ai/pricing (fetched 2026-07-17)

Measured / studies:

- https://blog.cloudflare.com/detecting-cgn-to-reduce-collateral-damage/ (2025-10-29)
- `research/2026-07-16-transcript-spike-results.md` (ours)

`[community report]`:

- https://github.com/jdepoix/youtube-transcript-api/issues/593 (2026-05-02)
- https://github.com/jdepoix/youtube-transcript-api/issues/467 (2025-07-02)
- https://github.com/jdepoix/youtube-transcript-api/issues/552 (2025-12-28)
- https://github.com/jdepoix/youtube-transcript-api/issues/511 (2025-08-12)
- https://github.com/jdepoix/youtube-transcript-api/issues/421 (2025-05-11)
- https://github.com/yt-dlp/yt-dlp/issues/15724 (2026-01-28)
- https://github.com/yt-dlp/yt-dlp/issues/16147 (2026-03-06)
- https://github.com/yt-dlp/yt-dlp/issues/13075 (2025-05-02)
- https://github.com/yt-dlp/yt-dlp/pull/13234 (2025-05-20)
- https://github.com/hallelx2/youtube-transcript-ts/issues/1 (2026-04-13)
- https://github.com/kimtaeyoon83/mcp-server-youtube-transcript/pull/33 (2026-05-12)
- https://github.com/iv-org/invidious/pull/4001 (2023-07-23)
- https://github.com/Nabil-MEDIOUNI/ytextract (2026)
- https://github.com/Avinashvelu03/yt-transcript-pro (2026-04-21)
- https://skipthewatch.com/blog/youtube-transcript-rate-limit (2026-05-14)
- https://www.socialcrawl.dev/blog/youtube-data-api-2026 (2026-06-19)
- https://stackoverflow.com/questions/79577013 (2025-04-16)

`[vendor claim]`:

- https://vidnavigator.com/en/blog/bulk-youtube-transcript-guide (2026-04-17)
- https://transcriptapi.com/blog/fix-youtube-transcript-api-errors (2026-05-19)
