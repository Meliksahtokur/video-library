# Research records

This directory is for verifiable research output. Where possible, each report
carries:

- the review date;
- the upstream repo URL and HEAD commit;
- the exact files/functions reviewed;
- a separation between a documentation claim and source evidence;
- a bounded summary of the commands used;
- open unknowns and a suggested spike.

Reviews of equivalent open-source repositories are kept separately, and
canonically, in [`equivalent-projects/`](equivalent-projects/). This directory is
for the transcript spike and other product research.

Expected outputs:

- the open-source video/transcript project review;
- the transcript spike sample and measurement plan;
- the spike results and the ADR-0002 decision.

Current taxonomy research:

- [`youtube-captions-taxonomy-2026/`](youtube-captions-taxonomy-2026/) contains
  the source-labeled acquisition and taxonomy research, its verification report,
  and the installed-source correction record;
- [`taxonomy-v1/`](taxonomy-v1/) contains the semantically matched Markdown and
  JSON review drafts. The draft is flat and unfrozen; unresolved labels remain
  proposals rather than taxonomy data.

## Rerunning the Phase 0B measurement

When the local gitignored fixture is available, prepare and run the measurement
environment as follows:

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r research/transcript-spike-requirements.txt
PYTHONPATH=src .venv/bin/python scripts/run_transcript_spike.py \
  --manifest research/fixtures/transcript-sample-v1.json \
  --output research/results/transcript-spike-YYYY-MM-DD.json \
  --report research/YYYY-MM-DD-transcript-spike-results.md
```

The command uses no cookie or proxy, runs providers sequentially, and writes only
VTT subtitles to a temporary directory. A 429 or block opens the affected
provider circuit while healthy jobs for another provider continue. The deferred
job is retried with one probe after cooldown. `yt-dlp` performs no internal
retry; the engine-owned harness controls pacing, retry, and cooldown. Never
commit raw `research/results/` files because they can contain video IDs.
