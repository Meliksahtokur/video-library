---
title: "Verification Report — YouTube Caption Acquisition & Taxonomy Induction Research (2026)"
part: verification
tags: [verification, quality-audit, cross-check]
date: 2026-07-17
scope: "Research files 00–07, plus code-correction record 09"
method: "Rechecked every original finding against edited source files, installed provider source, and directly relevant primary or issue sources"
---

# Verification Report

## Re-verification summary

The initial audit found two contradictions, 26 major findings, and 12 minor
editorial or confidence findings. This maintenance pass reviewed every item.
Known-false provider headlines were corrected in the original research files,
not merely in `09-code-verified-corrections.md`.

| Result | Count |
|---|---:|
| Resolved by correction, qualification, sourcing, or removal | 37 |
| Resolved handling with an explicit `UNVERIFIED` record | 3 |
| Open action items | 0 |

`UNVERIFIED` does not mean a finding was skipped. It is the resolved, honest
handling where the original evidence cannot support a stronger claim.

## Critical findings

| ID | Status | Resolution |
|---|---|---|
| C1 | Resolved | `01-part-a-rate.md` now treats single-address scope, reputation weighting, and token-bucket behavior as hypotheses, not facts. |
| C2 | Resolved | `07-synthesis.md` uses the same uncertainty and no longer promotes per-IP blocking to a definitive finding. |

## Major findings

| ID | Status | Resolution and evidence |
|---|---|---|
| M1 | Resolved — `UNVERIFIED` | The original issue-comment URL was truncated. Both historical references explicitly say so; no comment ID was guessed. |
| M2 | Resolved — `UNVERIFIED` | HERCULES now links its specific arXiv record, https://arxiv.org/abs/2506.19992. The record verifies the paper and package description but lists no repository; public source availability remains explicitly unverified. |
| M3 | Resolved | The generic ICML page was replaced by the specific preprint https://arxiv.org/abs/2602.15012. The text now states that preference elicitation is adjacent, not evidence for a taxonomy-freeze threshold. |
| M4 | Resolved | The 30-video, 394-label, 89%-singleton observation is marked `[measured]`. |
| M5 | Resolved | The 21-video/30-video singleton ratios are marked `[measured]`. |
| M6 | Resolved | The label-fragmentation examples are marked `[measured]`. |
| M7 | Resolved | The 394/352/42 distribution in `05-part-b-structure.md` is marked `[measured]`. |
| M8 | Resolved | The 84% section-coverage figure is marked `[measured]`. |
| M9 | Resolved | Reputation weighting is qualified as an undocumented inference. |
| M10 | Resolved | Leaky-bucket/token-bucket behavior is one possible explanation, explicitly `[unknown]`. |
| M11 | Resolved | Modem-restart effectiveness is unknown and conditional on an address change and block scope; unsupported Turkish DHCP generalizations were removed. |
| M12 | Resolved | The six-hour conclusion is limited to one measured recovery and is not generalized. |
| M13 | Resolved | The unsupported cold-address ceiling was removed; the ceiling remains unknown. |
| M14 | Resolved | The unsupported 1–5 requests/hour range was removed. No numeric sustainable rate is claimed. |
| M15 | Resolved | The unsupported `tv` block-resistance claim was removed. |
| M16 | Resolved | Installed-source inspection reversed the provider-order conclusion: `youtube-transcript-api` remains primary pending a controlled benchmark. |
| M17 | Resolved | Unmeasured response-size and bandwidth estimates were removed. Request shapes are code-verified; bytes and costs remain unknown. |
| M18 | Resolved | The claim that model choice is irrelevant at 30 videos was removed; direct comparison is required. |
| M19 | Resolved | The tens-of-milliseconds pgvector claim was removed; exact search requires a project benchmark. |
| M20 | Resolved | Unsupported provider-by-provider Turkish CGNAT claims were removed. The remaining official Turk Telekom protocol verifies only the operator-scale mechanism, not a subscriber's status: https://toptan.turktelekom.com.tr/media/yg5isbhi/pts-ek-protokol-010422.pdf. |
| M21 | Resolved | The cookie-backed community report now links https://github.com/yt-dlp/yt-dlp/issues/11981 and is presented as anecdotal, not official behavior. |
| M22 | Resolved | Account-risk wording now links https://github.com/yt-dlp/yt-dlp/issues/15724 and preserves the maintainer's uncertainty about detector and threshold. |
| M23 | Resolved | Unsupported canvas/WebGL/font mechanisms were removed. The remaining maintenance claim links yt-dlp issue https://github.com/yt-dlp/yt-dlp/issues/14404. |
| M24 | Resolved | The flat/faceted recommendation is labeled `[unknown — synthesis]`, not presented as a measured threshold. |
| M25 | Resolved | Reviewing the 42 recurring labels is labeled `[measured + unknown]` and framed as v1 candidate review, not a published freeze rule. |
| M26 | Resolved — `UNVERIFIED` | The 20–50 terms/100 documents threshold is retained only as an explicitly `UNVERIFIED` rule of thumb. |

## Minor findings

| ID | Status | Resolution |
|---|---|---|
| m1 | Resolved | A1 now asks what can be established rather than promising a definitive mechanism. |
| m2 | Resolved | The modem observation is described as unable to distinguish time from address change. |
| m3 | Resolved | The section describes a lack of public evidence, not evidence against subnet blocking. |
| m4 | Resolved | The 21-video run is called confounded, not proven contaminated by a specific limiter design. |
| m5 | Resolved | The 2025-versus-2026 explanation is `[unknown]`; no cause is ranked without evidence. |
| m6 | Resolved | Subtitle PO-token policy is tied to installed yt-dlp 2026.07.04 and may change. |
| m7 | Resolved | The residential-proxy row reports upstream guidance without anthropomorphizing YouTube's internal classification. |
| m8 | Resolved | The chunking conclusion now says the literature neither validates nor rejects the noisy-transcript regime. |
| m9 | Resolved | pgvector lifecycle costs now include embedding generation, storage, migration, and tuning. |
| m10 | Resolved | The project virtual environment is currently Python 3.12.13; the earlier audit's Python 3.11.15 process context did not describe the project runtime. |
| m11 | Resolved | The methodology says six research files were produced in parallel and the synthesis followed afterward. |
| m12 | Resolved | The singleton rate is consistently described as fragmentation evidence and a bounded review signal, not “not a problem.” |

## Code-verified corrections propagated to original files

The original files now carry the corrections recorded in
`09-code-verified-corrections.md`:

1. `youtube-transcript-api` 1.2.4 uses GET `/watch`, POST InnerTube player as
   ANDROID, then GET the caption `baseUrl`; the old two-request legacy-only
   description is gone from `01-part-a-rate.md`, `02-part-a-tools.md`, the README,
   and synthesis.
2. Installed yt-dlp 2026.07.04 has no client with
   `SUBS_PO_TOKEN_POLICY.required=True`; media GVS policies are no longer presented
   as caption requirements.
3. yt-dlp's `tv` client requires the JavaScript player, so the old one-request,
   ~6×-cheaper headline and provider-order reversal were removed.
4. Address-versus-subnet block scope remains unresolved and `BLOCK_COOLDOWN` was
   not changed.

## Remaining unverifiable source items

Only these records intentionally remain `UNVERIFIED`:

1. The original truncated issue-comment URL behind two historical rate-limit
   references. The claims are not used as verified evidence.
2. Whether HERCULES has a public source repository. The paper is verified; no
   repository URL is asserted.
3. The 20–50 recurring terms or 100 documents taxonomy-freeze rule of thumb. It
   is clearly labeled as a project heuristic, not research evidence.

There are no remaining TODO findings from the initial audit.

## Additional full-diff finding

The final commit-scope review found one issue outside the initial checklist in
`03-part-a-apis.md`: Supadata was described as both having and not having MCP,
hosted-provider mechanisms were generalized without evidence, and some cost
comparisons mixed volatile or undisclosed credit assumptions. The file was
rewritten from first-party pages checked on 2026-07-17:

- https://supadata.ai/pricing and https://docs.supadata.ai/
- https://transcriptapi.com/
- https://www.scrapingdog.com/youtube-transcripts-api/ and
  https://www.scrapingdog.com/pricing/
- https://outlierkit.com/app/pricing
- https://developers.google.com/youtube/v3/docs/captions/download

The corrected file lists MCP for Supadata, confines proxy/captcha claims to the
vendor that explicitly makes them, distinguishes annual billing from monthly
usage-equivalent arithmetic, and leaves undisclosed transcript credit rates
unknown. No hosted provider was live-tested.
