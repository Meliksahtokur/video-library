---
title: "Code-Verified Corrections — YouTube Caption Acquisition (2026)"
part: corrections
tags: [corrections, source-code, youtube-transcript-api, yt-dlp]
date: 2026-07-17
---

# Code-Verified Corrections

These corrections record facts verified from the installed library source during the 2026-07-17 review.
They have also been propagated into the original research files and synthesis;
this file remains as the correction and provenance record.

## 1. `youtube-transcript-api` request flow

`youtube-transcript-api` 1.2.4 uses a three-request fetch flow: `GET /watch` to regex-scrape `INNERTUBE_API_KEY` → `POST /youtubei/v1/player` with `INNERTUBE_CONTEXT` using `clientName=ANDROID, clientVersion=20.10.38` → `GET` the caption `baseUrl` (timedtext). It is not a "legacy plain GET" and identifies as ANDROID, not WEB. [source code: `_transcripts.py`, `_settings.py`]

## 2. yt-dlp caption PO-token policy

No yt-dlp client in 2026.07.04 requires a PO token for captions. `SUBS_PO_TOKEN_POLICY` is `required=False` for every client, including `web`; `web`'s `PLAYER_PO_TOKEN_POLICY` is `required=False`. The only `required=True` policy is `GVS_PO_TOKEN_POLICY` for `web` and `android`, which governs streaming media and is never fetched here. [source code: `_base.py` `INNERTUBE_CLIENTS` after `build_innertube_clients()`]

## 3. yt-dlp `tv` JavaScript-player cost

The yt-dlp `tv` client gets `REQUIRE_JS_PLAYER=True` by default; `android` sets it to `False`. Therefore, `tv` must fetch and execute `base.js`. With on-disk `base.js` caching disabled in 2026, `tv` refetches `base.js` per process. This makes the prior desk research claim that "yt-dlp tv is ~6× cheaper" backwards; the provider order remains `youtube-transcript-api` primary and yt-dlp fallback. [source code + community report: yt-dlp issue #15099]

## 4. Block-scope uncertainty

The single-address-versus-/24 blocking question is unresolved by desk research: two research rounds produced opposite confident answers from weak or off-target evidence. Only a controlled experiment can resolve it. `BLOCK_COOLDOWN` stays as-is pending that measurement. [measured / unknown]
