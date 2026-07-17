---
title: "Part A: YouTube Rate Limiting Mechanics (2026)"
part: A
topic: rate-limiting
tags: [part-a, rate-limiting, ip-blocking, cgnat, youtube, innertube]
date: 2026-07-17
---

# Part A: YouTube Rate Limiting Mechanics (2026)

## A1. Mechanism — What can be established about caption rate limiting in 2026?

### The endpoint architecture

YouTube captions are served through two distinct paths:

1. **`youtube-transcript-api` 1.2.4** — The library performs three requests: GET `/watch` to extract `INNERTUBE_API_KEY`, POST `/youtubei/v1/player` with the ANDROID client context to obtain caption tracks, then GET the selected caption `baseUrl` (timedtext). The earlier two-request, watch-page-only description was incorrect. [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/v1.2.4/youtube_transcript_api/_transcripts.py)

2. **InnerTube API (`/youtubei/v1/player`)** — The modern JSON API that `yt-dlp` uses. Requires a properly-formed `context` object with client name, version, and user-agent. Some clients also require PO tokens (proof-of-origin) for video playback. [source code] (https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_base.py#L97-L400)

### What the rate-limiting counter is

**The counter is most likely per-IP rather than per-/24, per-ASN, or per-session, but this remains unproven.** Evidence:

- The `youtube-transcript-api` error message explicitly states: "YouTube is blocking requests from **your IP**" — singular, not "your subnet" or "your network." [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/main/youtube_transcript_api/_errors.py)
- Historical note only, not evidence: an earlier community-report URL was
  truncated and cannot be verified. `UNVERIFIED`; no comment ID or mechanism is inferred.
- The `WebshareProxyConfig` in `youtube-transcript-api` v1.2.4 rotates through individual residential IPs. The fact that this is the recommended and working solution implies per-IP blocking. [official docs] (https://github.com/jdepoix/youtube-transcript-api?tab=readme-ov-file#working-around-ip-bans-requestblocked-or-ipblocked-exception)

### Reputation weighting

The observations are consistent with **reputation-weighted** blocking rather than a simple counter, but YouTube does not document the mechanism. [unknown — inference] Evidence:

- Cloud provider IPs (AWS, GCP, Azure) are **preemptively blocked** — they don't even get a single request through. The error message explicitly calls this out: "most IPs from cloud providers are blocked by YouTube." [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/main/youtube_transcript_api/_errors.py)
- The user's residential-IP run completed ~80–110 requests over ~30 hours before a block, while the library warns that cloud-provider addresses may be blocked immediately. [measured + source code]
- The user's benchmark at 20:00 UTC (~60 calls) succeeded; the block appeared hours later at 01:37 after ~21 more calls. A leaky-bucket or token-bucket design is one possible explanation, not an established mechanism. [measured + unknown]

### Decay behavior

**Unknown whether the counter decays gradually or resets at a fixed interval.** The user's data shows a block lasting ~7 hours, but the confounder (modem restart) prevents determining whether time or IP change lifted it. No published research or community measurement exists on the decay function.

**Verdict:** Single-address and reputation effects are plausible, and a token-bucket design is one possible model, but none is proven. The exact algorithm is not publicly documented. [unknown]

---

## A2. Does YouTube block single addresses or subnets?

### The critical question

If YouTube blocks at /24 or ASN granularity, changing only the address inside that
scope would not help. If it blocks individual addresses, a genuinely new address
could escape the block. Whether a modem reconnect changes the address is provider-specific.

### Evidence for single-address blocking

**The evidence strongly favors single-address (per-IP) blocking:**

1. **Rotating residential proxies work.** Webshare and similar services rotate through individual IPs within shared pools. If YouTube blocked at /24 granularity, rotating within the same provider's pool would frequently hit already-blocked subnets. The fact that this is the recommended and working solution implies per-IP blocking. [community report] (https://github.com/jdepoix/youtube-transcript-api/issues/593)

2. **The error message says "your IP"** — not "your network" or "your subnet." While error messages are not authoritative, they reflect the blocking granularity as understood by the library maintainer who reverse-engineered the endpoint. [source code]

3. **The user's own data does not distinguish the hypotheses.** The block cleared after both elapsed time and a modem restart, so the observation is compatible with single-address blocking but cannot identify whether time, address change, or both caused recovery. [measured]

### Lack of public evidence about subnet blocking

The reviewed public sources did not document /24- or ASN-level blocking for the caption endpoints. This is only a search result and cannot establish that subnet blocking does not occur. [unknown]

### Does a modem restart reliably clear blocks?

**Unknown.** A restart helps only if it changes the public address and if the block is scoped to that address. The possible mechanism is:

1. The access network may assign a dynamic public address.
2. A reconnect may request or receive a different address, depending on provider policy.
3. The new address may fall inside or outside the former prefix.
4. If YouTube blocks per-IP, the new IP is unblocked.

**Caveats:**
- Some providers reassign the same address after a reconnect; no provider-specific behavior is assumed here. [unknown]
- If the user is behind CGNAT (see A5), the public IP is shared and a modem restart may not change it — the CGNAT gateway's IP is what YouTube sees, and that changes on the ISP's schedule, not the user's.
- The user's confounder (time vs. restart) remains unresolved. The only way to rule one in or out is a controlled experiment: trigger a block, wait without restarting, and measure time-to-clear. Then trigger another block, restart immediately, and measure again.

### Diagnostic method

To determine whether a modem restart changes your public IP:

```bash
# Record current public IP
curl -s https://api.ipify.org && echo

# Restart modem, wait for reconnect

# Record new public IP
curl -s https://api.ipify.org && echo

# Check if the first three octets match (same /24)
# If the IP changed and the block cleared, single-address blocking is confirmed
# If the IP changed but the block persisted, subnet blocking is possible
```

**Verdict:** The honest answer is that **single-address blocking is the most likely mechanism** based on all available evidence, but it has never been definitively proven. The user's own data is consistent with this interpretation but confounded. A controlled experiment is the only way to be certain. [unknown — high confidence but unproven]

---

## A3. Duration — Is ~7 hours typical?

### Published or community-measured figures

**No published figure exists.** No academic paper, no YouTube engineering blog, no systematic community measurement has quantified the block duration for the timedtext/InnerTube caption endpoints.

The closest data points:

- The user's own measurement: **~7 hours** (01:37 to 08:40, with the modem restart confounder). This is the only timestamped measurement available in any public source as of 2026-07. [measured]
- GitHub issue #467 (July 2025): user reported "429 Client Error: Too Many Requests" but did not measure block duration. [community report] (https://github.com/jdepoix/youtube-transcript-api/issues/467)
- GitHub issue #536 (October 2025): "Too many request" — no duration measured. [community report] (https://github.com/jdepoix/youtube-transcript-api/issues/536)
- The `youtube-transcript-api` README does not specify a retry interval. The library raises `IpBlocked` and leaves retry logic to the caller. [official docs]

### What retry interval do people use?

**Unknown.** No community consensus exists. The `youtube-transcript-api` library does not implement automatic retry with backoff for IP blocks — it raises an exception and expects the caller to handle it. The `retries_when_blocked` parameter in `WebshareProxyConfig` (default: 10) retries with a **new proxy IP** on each attempt, not with a time delay. [source code] (https://github.com/jdepoix/youtube-transcript-api/blob/main/youtube_transcript_api/proxies.py)

Issue #612 (open, 2026-07-04) identifies a bug: the retry logic only works for GET requests (timedtext endpoint) but not for POST requests (InnerTube endpoint), because urllib3's `Retry` excludes POST by default. This means the InnerTube path gets zero retries on 429. [source code] (https://github.com/jdepoix/youtube-transcript-api/issues/612)

### Recommendation

The single measured recovery took more than seven hours, so six hours was shorter than that one observation; it is not enough evidence for a general retry interval. [measured] A conservative provisional policy is:

- **Minimum: 8 hours** — based on the user's single measurement of ~7 hours, with a safety margin.
- **Better: 12 hours** — conservative, ensures the block has fully decayed.
- **Best: Measure it.** Run a controlled experiment: trigger a block, record the exact time, poll every 30 minutes until the block clears, and record the duration. Repeat 3–5 times to establish a distribution. This is the only way to get a real number.

**Verdict:** The honest answer is **unknown** — the user's ~7-hour measurement is the only data point in existence. A controlled experiment is the only way to get a real number. Until then, 8–12 hours is a defensible retry interval. [unknown]

---

## A4. Sustainable Rate

### What rate is empirically sustainable?

**No published measurement exists for the timedtext/caption endpoints specifically.** The following is extrapolated from related data:

- The user's own data: **~80–110 requests over ~30 hours** triggered a block. This implies a sustainable rate below ~3–4 requests/hour, but this is contaminated by the ~60-call burst 6 hours earlier. [measured]
- Historical note only, not evidence: an earlier community-report URL about
  proxy guidance was truncated. `UNVERIFIED`; the rate claim is not retained.

### Is the "21 videos" figure meaningful?

**It is not a clean cold-start measurement.** The ~60 calls made 5.5 hours earlier are a confounder, so the 21-video figure cannot establish a fresh-address ceiling. [measured]

- The 20:00 UTC benchmark (~60 calls) and the 01:33–01:37 batch (21 calls) are only ~5.5 hours apart.
- If the limiter retains state for hours, the earlier burst may have affected the later batch; the mechanism and retention period are unknown.
- The cold-address ceiling remains unknown. The successful 60-call benchmark shows only that one run reached 60 under its particular prior state; it does not establish a reusable 50–100+ range.

### Recommendation

**Do not treat 21 as a design constant.** The user should measure the cold-IP ceiling directly:

1. Get a fresh IP (modem restart or proxy).
2. Fetch transcripts at a controlled rate (e.g., one every 10 seconds) until blocked.
3. Record the count. Repeat 3–5 times.
4. This gives a real ceiling for a single IP.

No verified source or controlled measurement supports a numeric sustainable rate for one residential address. [unknown]

**Verdict:** The sustainable rate and cold-address ceiling are unknown. The 21-video figure is confounded and should not be used as a design constant. [unknown]

---

## A5. CGNAT — Carrier-Grade NAT and YouTube Blocking

### Is CGNAT a real problem for YouTube caption fetching?

**Yes, in theory. Unknown in practice for YouTube specifically.**

If the user is behind CGNAT, their "public" IP is shared with dozens or hundreds of other subscribers. YouTube's per-IP counter would aggregate all subscribers' traffic. This means:

- **No amount of polite pacing on the user's part can prevent blocks** — a neighbor watching YouTube normally could push the shared IP over the threshold.
- **A modem restart would not change the public IP** — the CGNAT gateway's IP is assigned by the ISP, not by the user's DHCP lease.
- **The block would affect all subscribers behind the same CGNAT gateway** — the user's block could be caused by a stranger's traffic.

**Evidence that this is real for YouTube specifically:** None. No published measurement, no community report, no GitHub issue describes CGNAT-specific YouTube blocking. This is a theoretical risk, not a confirmed problem. [unknown]

However, CGNAT is known to cause issues with other rate-limited services (gaming, P2P, some APIs), and the mechanism is the same. The risk is real even if unmeasured.

### Linux commands to determine if you are behind CGNAT

The user knows about RFC 6598 (`100.64.0.0/10`). Here is the complete diagnostic method:

#### Step 1: Check your public IP as seen by the internet

```bash
curl -s https://api.ipify.org && echo
# or
curl -s https://ifconfig.me && echo
# or
dig +short myip.opendns.com @resolver1.opendns.com
```

Record this IP. Call it `PUBLIC_IP`.

#### Step 2: Check your WAN IP as seen by your router

```bash
# On the router itself (if you have SSH access):
ip addr show | grep "inet " | grep -v 127.0.0.1

# Or check the router's web interface under "WAN Status" or "Internet"
# Look for the "WAN IP Address" or "IPv4 Address"
```

Record this IP. Call it `WAN_IP`.

#### Step 3: Compare

- **If `WAN_IP` == `PUBLIC_IP`:** You are NOT behind CGNAT. Your router has a public IP.
- **If `WAN_IP` is in `100.64.0.0/10` (100.64.x.x – 100.127.x.x):** You ARE behind CGNAT. This is the RFC 6598 shared address space.
- **If `WAN_IP` is in `10.0.0.0/8`, `172.16.0.0/12`, or `192.168.0.0/16`:** Your router is behind another NAT device (double NAT). This could be CGNAT or a second router. Check the upstream device.
- **If `WAN_IP` != `PUBLIC_IP` and `WAN_IP` is not in RFC 1918 or RFC 6598 space:** You may be behind a transparent proxy or a non-standard NAT setup. This is rare on residential ISPs.

#### Step 4: Traceroute confirmation

```bash
traceroute -n 8.8.8.8
```

Look at the first few hops. If hop 2 or 3 is in `100.64.0.0/10`, you are behind CGNAT. If all hops are public IPs, you are not.

#### Step 5: Check for consistent public IP across restarts

```bash
# Record public IP
curl -s https://api.ipify.org && echo
# Restart modem
# Record public IP again
curl -s https://api.ipify.org && echo
```

If the public IP **never changes** across multiple modem restarts, you are likely behind CGNAT (the CGNAT gateway's IP is static or sticky). If it changes, you are likely on a direct public IP.

#### Step 6: Check with your ISP

Do not infer CGNAT status from the provider name or plan. The reviewed official
Turk Telekom wholesale protocol defines CGNAT as an operator-scale mapping of
many virtual and real addresses, which verifies that the mechanism exists in the
operator context but does not establish whether any particular retail subscriber
or competitor uses it. [official document]
(https://toptan.turktelekom.com.tr/media/yg5isbhi/pts-ek-protokol-010422.pdf)

Ask the ISP whether a public address is available; do not assume availability or price.

### What to do if you are behind CGNAT

1. **Ask the ISP whether the line uses CGNAT and whether a public address is available.** Availability and pricing are provider- and plan-specific.
2. **Use a VPN with a dedicated IP** — but this puts you in a datacenter IP range, which YouTube preemptively blocks. Not recommended.
3. **Use residential proxies** — this bypasses CGNAT entirely by routing through someone else's residential IP. This is the `youtube-transcript-api` maintainer's recommended approach. [community report]
4. **Use a hosted transcript API** — Supadata, TranscriptAPI, etc. handle the IP problem for you (see `03-part-a-apis.md`).

**Verdict:** CGNAT is a real theoretical risk but unmeasured for YouTube specifically. The diagnostic method above will determine whether the user is affected. If the user is behind CGNAT, the entire "polite pacing from one IP" strategy is invalid — the shared IP aggregates strangers' traffic. [unknown — diagnostic method provided]

---

## Key Uncertainties

1. **The exact rate-limiting algorithm (token bucket parameters, refill rate, burst size) is YouTube's trade secret and has never been publicly documented.** All claims about mechanism are inferences from behavior, not confirmed facts.

2. **Whether YouTube blocks single addresses or subnets has never been definitively proven.** The evidence favors single-address blocking, but a controlled experiment is the only way to be certain.

3. **The block duration distribution is unknown.** The user's ~7-hour measurement is the only timestamped data point in any public source. No community measurement, no published figure, no official documentation exists.

4. **The sustainable request rate from a single residential IP is unknown.** The user's 21-video figure is contaminated by prior traffic. The cold-IP ceiling is unmeasured.

5. **Whether CGNAT causes YouTube blocking specifically is unmeasured.** The mechanism is theoretically sound, but no evidence exists for YouTube's caption endpoints.

6. **The confounder in the user's data (modem restart vs. time) remains unresolved.** A controlled experiment is the only way to rule one in or out.

7. **The decay function of the rate limiter (gradual vs. fixed-interval reset) is unknown.** No measurement exists.
