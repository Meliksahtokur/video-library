# BiliSum

- URL: https://github.com/lycohana/BiliSum
- Branch/HEAD: `master` / `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f`
- Reviewed commit date: 2026-06-25
- Licence: MIT (`LICENSE` present)
- Stack: Python workspace + FastAPI/service + desktop/web; SQLite/Chroma
- GitNexus: 5,246 nodes, 16,287 edges, 261 clusters, 300-flow limit
- Approximate test files: 46; 6 CI workflows

## The actual YouTube flow

Earlier research described BiliSum as subtitle-first for YouTube; the source does
not support that.

`packages/core/src/video_sum_core/pipeline/real.py::_run_from_url`:

```text
normalize URL + yt-dlp probe
    -> if the platform is Bilibili, try the subtitle API
    -> if the platform is YouTube, this step is skipped
    -> audio download
    -> configured ASR
    -> transcript snapshot
    -> summary
    -> optional visual note
```

So at this commit it is a YouTube audio/ASR pipeline, not a YouTube caption
adapter.

## Strengths

- Local Whisper, FunASR, SiliconFlow and multimodal ASR providers.
- Configurable chunk duration and concurrency for long audio.
- Running crash-prone native ASR in a separate subprocess.
- Carrying the subprocess result through a progress file and an output artifact.
- Retrying transport errors separately from semantic/provider errors.
- Summarizing an existing transcript from a transcript task input, without
  redoing ASR.
- Task history, export and a local-first knowledge index.
- MIT licence and a meaningful CI/test surface.

## What we take

- A separate `AsrProvider` protocol for videos without captions.
- Downloading audio once and reusing it across provider fallbacks.
- Chunking/checkpointing for long media, with bounded concurrency.
- ASR subprocess crash isolation.
- Persisting the transcript snapshot before enrichment.

## What should not be taken

- Automatic audio download on a YouTube video without first looking for a
  transcript.
- The whole China/Bilibili-focused service and desktop runtime.
- Chroma, VLM, screenshot and mind-map surfaces in V1.
- Making a platform-specific dev pipeline a dependency.

## Can it be used directly?

Integrating it as a service is far too heavy. If an ASR exception worker is ever
needed, its MIT-licensed subprocess/chunk ideas can be adapted selectively.

## Verdict

Not an equivalent for transcript acquisition; the best Python reference for the
opt-in ASR last-resort path on videos without captions.
