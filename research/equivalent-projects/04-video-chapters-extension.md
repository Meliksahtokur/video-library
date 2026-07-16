# video-chapters-extension

- URL: https://github.com/dpolivaev/video-chapters-extension
- Branch/HEAD: `main` / `73e6d010ff829e97c89ff1c97a53fd771393c3e9`
- Reviewed commit date: 2025-12-18
- Licence: GPL-3.0 or later
- Stack: JavaScript browser extension, with domain entity/repository layers
- GitNexus: 1,274 nodes, 2,870 edges, 122 clusters, 106 flows
- Approximate test files: 35; 2 CI workflows

## Extraction flow

`src/content/content.js::YouTubeIntegration.scrapeTranscriptFromDom`:

1. Checks for an existing transcript panel.
2. Opens the panel via the toggle button or the three-dot menu.
3. Waits for `ytd-transcript-segment-renderer` rows.
4. Extracts timestamp + text.
5. Closes the panel if it opened it itself.

## Strengths

- A far simpler, more readable DOM flow than SubtideX's.
- Domain objects such as `VideoTranscript`, `VideoUrl` and `ChapterGeneration`.
- Watch/Shorts/Live URL normalization.
- A meaningful unit test surface for extension code.
- API key and provider access are separated into an infrastructure layer.

## Limits

- Bound to the DOM transcript panel only; no captionTracks/Innertube fallback.
- The transcript output is flattened to plain text early, which weakens segment
  provenance.
- No playlist/batch/storage.
- Copying GPL code into a permissively licensed (MIT/Apache) project is not
  appropriate.

## What we take

Not code, but these design ideas:

- open the panel only when needed and restore the previous UI state;
- separate the browser integration from the domain model;
- normalize the URL as an immutable value object;
- protect selector behaviour with DOM fixture tests.

## Verdict

The clean architecture reference for the browser companion; no direct code reuse,
because of GPL. SubtideX's broad fallback coverage should be combined with this
project's modular structure.
