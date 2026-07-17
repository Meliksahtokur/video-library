# SubtideX

- URL: https://github.com/yniijia/SubtideX
- Branch/HEAD: `main` / `8738fa47fdc742477e3d59766b222509062e49ca`
- Reviewed commit date: 2026-06-29
- Licence: MIT (`LICENSE` present)
- Stack: plain Manifest V3 JavaScript extension
- GitNexus: 301 nodes, 838 edges, 22 clusters, 25 flows
- Tests/CI: no automated tests or workflows found

## The actual extraction flow

```text
getYouTubeSubtitles
    -> open the transcript panel + DOM capture
    -> MAIN-world InnerTube/get_transcript capture
    -> player captionTracks (unless PO-token gated)
    -> video textTracks
    -> a recovery message asking the user to open/refresh the panel
```

Source evidence:

- `content.js::getYouTubeSubtitles`
- `content.js::extractFromTranscriptPanel`
- `content.js::extractFromPlayerData`
- `innertube-extract.js::extractSubtitlesViaInnertube`
- `innertube-extract.js::captureTranscriptViaPanel`
- `background.js::handleInnertubeExtraction`

## Strengths

- It recognizes `exp=xpe` caption URLs that require a PO token, and does not
  fetch them blindly.
- It opens the transcript panel automatically and scrolls the virtualized
  container.
- It tries shadow/deep DOM, the old renderer and the new view-model variants.
- MAIN-world injection crosses the extension's isolated-world boundary correctly.
- It re-injects and pings the content script after an SPA navigation/reload.
- It requests only `activeTab`, `scripting`, `downloads`, `storage` and the
  YouTube host permission.
- Small distribution, with no dependency/build system.

## Weaknesses

- `content.js` and `innertube-extract.js` are very large, with many fallbacks
  nested in one file.
- No automated tests; high regression risk when the YouTube DOM drifts.
- The output is CSV-download oriented; there is no safe loopback import or
  pairing.
- Some brute-force DOM strategies carry a maintenance cost.

## The option of using it directly

Rather than making SubtideX a dependency as-is, there are two options:

1. a narrow fork with MIT attribution: add localhost ingest in place of export;
2. reimplement the same strategies with clean modules and test fixtures.

For portfolio quality the second is better; if selective parser/selector code is
reused, the copyright and MIT notice must be preserved.

## The scope of our browser companion

- `Add to Library`: send the video ID/URL.
- `Capture Transcript`: send panel/track segments as canonical JSON.
- Page identity/video ID validation.
- Pairing token + origin allowlist.
- No cookie/API key transmission.
- DOM fixtures and extension E2E tests.

## Verdict

The most useful MIT reference for the browser companion. It should be adapted
with a simplified architecture and a test surface added.

> **Note (2026-07-16):** the browser companion is deferred (ADR-0004) — the Phase
> 0B spike produced no problem subset for it to recover. This report stays as the
> reference for when a real case appears.
