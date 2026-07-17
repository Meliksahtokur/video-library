# yt-dlp

- URL: https://github.com/yt-dlp/yt-dlp
- Branch/HEAD: `master` / `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8`
- Reviewed commit date: 2026-07-14
- Licence: Unlicense (`LICENSE` present)
- Stack: Python package/CLI, a very broad extractor ecosystem
- GitNexus: 16,729 nodes, 60,006 edges, 628 clusters, 300-flow limit
- Approximate test files: 93; 13 CI workflows

## Relevant capabilities

- Playlist/channel discovery: `--flat-playlist` / `extract_flat`.
- Manual subtitles: `--write-subs`.
- Auto captions: `--write-auto-subs`.
- Language selection: `--sub-langs`, regex and `all`.
- Related files without downloading media: `--skip-download`.
- Subtitle request pacing: `--sleep-subtitles` and `--sleep-requests`.
- PO token context: `youtube:po_token=...subs+TOKEN` and provider plugins.
- Restart assistance: the download archive; it does not replace our canonical job
  store.

Source evidence:

- `yt_dlp/YoutubeDL.py::process_subtitles`
- the archive/extract-flat paths in `yt_dlp/YoutubeDL.py`
- `yt_dlp/options.py`
- the YouTube extractor modules

## The "single subtitle" explanation

Without `subtitleslangs`, `process_subtitles` picks the first suitable language
from the default preference chain with `[:1]`. That is not a hard limit.
`--sub-langs "tr,en.*,de"` or `all` selects several tracks.

`--concurrent-fragments` defaults to `1`, and that is DASH/HLS fragment download
concurrency, not subtitle/video concurrency. A worker pool at the playlist/video
level is the application's job.

## The form of direct use

Two options:

1. The Python API: closer to the info dict and the exceptions, but more coupled
   to internal shapes.
2. A subprocess CLI: cleaner process isolation, timeout/kill and versioning; it
   requires parsing temp output.

For the MVP a subtitle-only subprocess adapter is the safer boundary:

```text
yt-dlp --skip-download --write-subs --write-auto-subs
       --sub-langs POLICY --sub-format vtt/json3 --no-playlist URL
```

The temp directory is separated by job ID; output size and file count are
bounded, and cleanup runs on every result.

## Strengths

- Very active maintenance and a broad test/CI surface.
- An ecosystem that adapts fast to YouTube changes.
- Discovery, metadata, subtitles and — where needed — audio in the same adapter
  family.
- Manual/auto and multiple language tracks.

## Risks

- A large dependency and a broad attack surface; plugins can load automatically.
- `YTDLP_NO_PLUGINS` or an explicit trusted-plugin policy is required.
- The PO token/cookie/proxy operation can get complicated.
- Piling discovery + transcript + media responsibility onto a single yt-dlp call
  breaks error isolation.

## Verdict

Usable directly as the second direct provider and as the discovery fallback. Each
capability must be bounded by a separate adapter/command policy; the main domain
model must not be the yt-dlp info dict.

> **Executed note (2026-07-16):** it became the **fallback**. Over the 30-video
> fixture it reached 30/30 at a median of 8.82 s. Two facts from the run matter
> for the adapter:
>
> - The original harness opened **two** subprocesses per job (manual first, then
>   auto), each doing a full player extraction — roughly 4+ requests per video
>   against the API's ~2. That request surface is what triggered the block; it is
>   now a **single** call with `--write-subs --write-auto-subs --write-info-json`
>   together.
> - `--print` suppresses subtitle writing, so `--write-info-json` is used to read
>   the `subtitles`/`automatic_captions` maps instead. That costs no extra HTTP
>   request.
>
> Fixed extractor args: `youtube:client=tv;skip=translated_subs`. `client=tv`
> measured byte-identical to the default client. The high median comes mostly
> from its own `--sleep-subtitles 5`, not network latency. See ADR-0002 and
> `docs/transcript-acquisition.md` §7.
