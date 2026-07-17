---
title: "Part A: Caption Acquisition Tools & Techniques (2026)"
part: A
topic: tools
tags: [part-a, tools, youtube-transcript-api, yt-dlp, proxies, cookies, browsers, po-token]
date: 2026-07-17
---

# Part A: Caption Acquisition Tools & Techniques (2026)

## A6. What Changed 2025 → 2026?

### Was there a specific tightening?

**Yes — but it was gradual, not a single event.** The key changes:

1. **PO-token enforcement expanded for media delivery, but that is not the same as caption access.** In installed yt-dlp 2026.07.04, every client's `SUBS_PO_TOKEN_POLICY` has `required=False`, including `web`, `android`, and `tv`. The `required=True` policies for `web` and `android` are GVS policies for streaming media, which this subtitle-only project does not download. The earlier claim that `tv` was one of few caption clients exempt from a required token conflated those contexts. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_base.py)

2. **GVS PO tokens became video-ID-bound for `web_creator`** (mid-2025, detected by yt-dlp issue #16144, closed 2026-07-04). This means a PO token generated for one video cannot be reused for another — each video requires a fresh token. This was an "undetected enforcement experiment" that yt-dlp had to adapt to. [source code] (https://github.com/yt-dlp/yt-dlp/issues/16144)

3. **`web_creator` client now requires sign-in** (as of 2026-07). The `REQUIRE_AUTH: True` flag was added to the yt-dlp client configuration. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_base.py#L170)

4. **Cloud provider IPs are preemptively blocked** — this has been true since at least 2024, but the blocklist appears to have expanded. The `youtube-transcript-api` error message explicitly calls out AWS, GCP, and Azure. [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/main/youtube_transcript_api/_errors.py)

5. **`youtube-transcript-api` v1.2.0+ (2025)** introduced the `WebshareProxyConfig` as a first-class feature, acknowledging that direct access from a single IP is no longer viable for production use. The library's README was rewritten to center proxy usage. [official docs] (https://github.com/jdepoix/youtube-transcript-api?tab=readme-ov-file#working-around-ip-bans-requestblocked-or-ipblocked-exception)

### Is the user's memory wrong?

**Probably not — but the experience difference is explained by scale, not by a single policy change.**

The user "bulk-fetched transcripts last year and do[es] not remember this difficulty." Possible explanations:

1. **Lower volume last year.** If the user fetched fewer videos in a shorter window, they may have stayed under the rate limit without noticing it existed. The 2026 benchmark (~60 calls in one burst) would have triggered a block in 2025 too — the rate limiter existed then.

2. **Different IP reputation.** If the user was on a different ISP or had a different public IP last year, that IP may have had a better reputation score. Residential IP reputation is not static.

3. **Survivorship bias.** The user may have been blocked last year and simply not noticed — if the block cleared after a few hours and the user wasn't actively monitoring, they would have attributed the failure to a transient error.

4. **The PO token expansion did make things harder for yt-dlp specifically.** If the user used yt-dlp last year, the `tv` client (which doesn't require PO tokens) may have been the default. In 2026, yt-dlp's default client selection is more complex, and some paths now require PO tokens that didn't before. However, the user's primary tool is `youtube-transcript-api`, which uses the simpler `/api/timedtext` endpoint — this path has not changed significantly.

**Verdict:** There was no verified single policy-change date. Lower volume, different address reputation, client changes, or enforcement changes could each explain the user's experience; the available evidence cannot rank them. [unknown + source code]

---

## A7. Provider Order: `youtube-transcript-api` vs `yt-dlp` with `client=tv`

### The mechanism question

The current setup keeps `youtube-transcript-api` primary and the subtitle-only
yt-dlp adapter as fallback. Installed-source inspection corrects the earlier
request and token assumptions used to challenge that order.

### Are the `tv` client's caption URLs subject to PO-token gating?

**No yt-dlp client requires a PO token for caption access in installed version
2026.07.04.** This is version-specific and may change.

Evidence from the yt-dlp source code (`_base.py`, lines 322–390):

```python
'tv': {
    'INNERTUBE_CONTEXT': {
        'client': {
            'clientName': 'TVHTML5',
            'clientVersion': '7.20260707.07.00',
        },
    },
    'INNERTUBE_CONTEXT_CLIENT_NAME': 7,
    'SUPPORTS_COOKIES': True,
}
```

After yt-dlp builds its client table, `SUBS_PO_TOKEN_POLICY.required` is false for
all clients. `tv` also has `REQUIRE_JS_PLAYER=True`; `android` explicitly sets it
to false. [source code]
(https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_base.py)

GVS and player policies govern different request contexts from subtitle policy.
A media-playback token requirement cannot be used to infer the cost or reliability
of subtitle-only extraction.

### The `Subs` PO token context

`Subs` is a real PO-token context, but the installed policy table does not mark it
required for any client. The earlier `web`-only enforcement statement was false.

- yt-dlp defines a `STREAMING_DATA_FETCH_SUBS_PO_TOKEN` constant (`__yt_dlp_fetch_subs_po_token`) used when fetching subtitle data from the player response. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_video.py#L73)
- This policy belongs to yt-dlp's InnerTube extraction. `youtube-transcript-api`
  also obtains caption metadata through InnerTube but implements its own request flow.
- The extractor may still report captions missing when YouTube marks a particular
  track as token-gated; this is distinct from a client-wide `required=True` policy.

### Which is more block-resistant?

No controlled measurement establishes that `tv` is more block-resistant.
`youtube-transcript-api` 1.2.4 also uses InnerTube: GET `/watch` to discover the
API key, POST `/youtubei/v1/player` as ANDROID, then GET the caption `baseUrl`.
[source code]
(https://github.com/jdepoix/youtube-transcript-api/blob/v1.2.4/youtube_transcript_api/_transcripts.py)

### Is the provider order backwards?

**No.** The evidence used to reverse the order was wrong. yt-dlp's `tv` client
requires player JavaScript, and a fresh yt-dlp process may fetch `base.js` in
addition to player and subtitle requests. Installed `youtube-transcript-api`
performs three requests but avoids that JavaScript-player path. No controlled
caption benchmark shows `tv` using fewer requests or less bandwidth. [source code
+ community report]
(https://github.com/yt-dlp/yt-dlp/issues/15099)

**Recommendation:** If the user wants to maximize throughput from a single IP, they should:
1. Keep `youtube-transcript-api` primary on the present evidence.
2. Keep yt-dlp as an independently implemented fallback for provider-specific
   failures.
3. Measure request count, bytes, latency, and block outcomes before changing the
   order; do not infer them from client names or media PO-token policies.

**Verdict:** Keep the provider order. Caption PO-token policy does not favor `tv`,
and the `tv` JavaScript-player path invalidates the earlier one-request and ~6×
bandwidth claims. Block resistance remains unmeasured. [source code + unknown]

---

## A8. Proxies — Residential vs Datacenter vs Mobile

### Which actually work against YouTube in 2026?

| Proxy type | Works for captions? | Reason |
|-----------|---------------------|--------|
| **Residential** | ✅ Often | The `youtube-transcript-api` maintainer recommends rotating residential proxies after warning that cloud-provider addresses are commonly blocked; this is operational guidance, not evidence of YouTube's internal classification. [official docs] (https://github.com/jdepoix/youtube-transcript-api#working-around-ip-bans-requestblocked-or-ipblocked-exception) |
| **Datacenter** | ❌ No | YouTube preemptively blocks known datacenter IP ranges (AWS, GCP, Azure, DigitalOcean, etc.). The error message explicitly calls this out. [source code] |
| **Mobile** | ⚠️ Maybe | Mobile IPs (4G/5G) are residential in nature but often CGNAT'd. Some proxy providers offer mobile IPs. No specific evidence for YouTube caption endpoints. |
| **Static residential** | ⚠️ Short-term | Works initially but gets blocked after extended use — same as any single residential IP. The maintainer explicitly warns against "Static Residential" proxies. [official docs] |

### Realistic cost for ~10,000 transcripts

**The critical number: how many bytes does one caption fetch cost?**

The project has no controlled byte measurement. The request shapes below are
code-verified, but response sizes and totals remain unmeasured. [source code + unknown]

**Request breakdown for `youtube-transcript-api` (per video):**

1. **GET `/watch?v=...`** — extracts the InnerTube API key.
2. **POST `/youtubei/v1/player`** — ANDROID client context returns caption metadata.
3. **GET caption `baseUrl`** — downloads the selected timedtext track.

**Total per video:** unmeasured.

**Request breakdown for `yt-dlp` with `client=tv` (per video):**

1. Resolve and fetch the `tv` player JavaScript when required.
2. Fetch player metadata and caption track information.
3. Fetch the selected subtitle track.

**Total per video:** unmeasured; a fresh process can refetch player JavaScript.

**Bandwidth cost for 10,000 transcripts:**

| Method | Per-video bandwidth | Total for 10K videos | Cost at $5/GB (typical residential proxy) |
|--------|-------------------|----------------------|------------------------------------------|
| `youtube-transcript-api` | Unmeasured | Unmeasured | Cannot be calculated honestly |
| `yt-dlp` (tv client) | Unmeasured | Unmeasured | Cannot be calculated honestly |

**Proxy service costs (as of 2026-07):**

| Provider | Type | Pricing model | Cost for 10K transcripts |
|----------|------|--------------|------------------------|
| **Webshare** | Residential rotating | Volatile; verify at purchase time | Unknown without measured bytes |
| **BrightData** | Residential rotating | Volatile; verify at purchase time | Unknown without measured bytes |
| **Oxylabs** | Residential rotating | Volatile; verify at purchase time | Unknown without measured bytes |
| **IPRoyal** | Residential rotating | Volatile; verify at purchase time | Unknown without measured bytes |

**Note:** No 6× saving is established. Capture bytes at the adapter boundary before
making a provider-cost claim.

**Verdict:** Proxy bandwidth cost for 10,000 transcripts is unverified because
per-adapter bytes have not been measured. It cannot support a provider-order
decision. [unknown]

---

## A9. Cookies and Accounts

### Does supplying cookies help or hurt for caption requests?

**For `youtube-transcript-api` (timedtext endpoint): Cookies are unnecessary and potentially harmful.**

The `/api/timedtext` endpoint does not require authentication. Supplying cookies:
- **Does not help** — the endpoint returns the same data with or without cookies.
- **May hurt** — if the account gets banned, the cookies become invalid and the requests fail. The library's error message explicitly warns: "YouTube will eventually permanently ban the account that you have used to authenticate with! So only do this if you don't mind your account being banned!" [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/main/youtube_transcript_api/_errors.py)

**For `yt-dlp` (InnerTube path): Cookies can help with specific video types but carry ban risk.**

- **Age-restricted videos:** Require authentication. The `tv` client with cookies can access age-restricted content. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_video.py#L142)
- **Members-only videos:** Require authentication + premium subscription.
- **Bot-detection challenge:** issue reports show cases where browser-exported cookies permit yt-dlp access after an anonymous "sign in to confirm you're not a bot" response, but this is anecdotal and does not establish the mechanism. [community report] (https://github.com/yt-dlp/yt-dlp/issues/11981)

### Account ban risk in 2026

**The risk is real but poorly quantified.** The `youtube-transcript-api` maintainer's warning is the strongest statement available:

> "YouTube will eventually permanently ban the account that you have used to authenticate with!" [source code]

Key points:
- **Automation-only accounts have been reported permanently banned.** A yt-dlp maintainer described only a few such reports and did not claim a known detector or threshold. [community report] (https://github.com/yt-dlp/yt-dlp/issues/15724)
- The available reports are too sparse to rank established and new accounts by
  risk; the maintainer warning does not provide such a comparison.
- **The ban is permanent** — not a temporary suspension. The warning says "permanently ban."
- **No published data on ban frequency exists.** No one has systematically measured how many requests trigger a ban, or what account characteristics correlate with bans.

**Verdict:** For public caption-only fetching, cookies are **not recommended**.
Use authenticated access only for content that requires it and only after explicit
risk acceptance; neither a safe account profile nor a ban threshold is known.
[official docs + community report]

---

## A10. Browsers — Does browser automation help?

### The user's reasoning

> "A browser changes fingerprint but not IP, so if the block is per-IP then browser automation is expensive and useless here."

### Is the user wrong?

**The user is correct — with one nuance.**

**Why the user is right:**

1. **A browser does not change the public address.** If the block is scoped to the
   address, as the available evidence suggests but does not prove, a browser on the
   same connection does not evade that scope. [unknown]

2. **A per-video headless-browser transport adds a browser runtime and page-load
   work.** Its actual memory and latency cost has not been measured for this project.
   [unknown]

3. **A headless-browser transport is a high-maintenance fallback.** yt-dlp maintainers explicitly rejected Selenium/headless browser integration except as a last resort; the source does not identify canvas, WebGL, font, or navigator checks, so those mechanisms are not asserted here. [community report] (https://github.com/yt-dlp/yt-dlp/issues/14404)

**The nuance — where a browser *could* help:**

1. **PO token generation.** yt-dlp can use a browser-based PO token provider to generate valid PO tokens. This is not "browser automation for fetching captions" — it's using a browser once to generate a token, then using that token for many API requests. The browser is a token factory, not a transport. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/pot/)

2. **Cookie extraction.** A browser can be used once to log in and extract cookies, which are then used for API requests. Again, the browser is a one-time setup step, not a per-request transport.

3. **Captcha solving.** If YouTube presents a captcha (which it sometimes does for suspicious IPs), a browser can solve it interactively. But this requires human intervention or a captcha-solving service — not practical at scale.

**Verdict:** A browser is not evidence of an address-block bypass. It can still be
useful for explicit session-bound capabilities such as interactive transcript
capture, token generation, or cookie-backed access. Whether that improves caption
reliability must be measured; it is not settled by the address-scope hypothesis.
[unknown + community report]

---

## Key Uncertainties

1. **The exact date when PO token enforcement expanded to each client is not publicly documented.** The yt-dlp source code shows current requirements but not the timeline of changes. The "2025 → 2026 tightening" narrative is an inference from git history and issue tracker activity.

2. **Subtitle PO-token policy is version-specific.** No client requires a subtitle
PO token in installed yt-dlp 2026.07.04, but upstream policy or server behavior can
change.

3. **Per-adapter request bytes are unmeasured.** The removed estimates were not a
systematic measurement and cannot support cost or provider-order conclusions.

4. **Proxy pricing is volatile.** The prices quoted are as of 2026-07 and may change. Webshare's referral-code relationship with the `youtube-transcript-api` maintainer is disclosed in the README — this is a potential conflict of interest in the maintainer's recommendation. [official docs — referral links disclosed]

5. **Account ban risk is unquantified.** No one has published data on how many requests trigger a ban, what account characteristics correlate with bans, or whether the ban is truly permanent. The `youtube-transcript-api` maintainer's warning is the strongest statement available but is not backed by published data.

6. **The `tv` client's long-term viability is uncertain.** YouTube has been gradually restricting TV-based access (e.g., `tv_downgraded` now requires auth). The `tv` client may eventually require PO tokens or authentication, at which point the user's fallback would need to change.
