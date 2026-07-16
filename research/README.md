# Araştırma kayıtları

Bu dizin doğrulanabilir araştırma çıktıları içindir. Her rapor mümkünse şunları
taşır:

- inceleme tarihi;
- upstream repo URL ve HEAD commit;
- incelenen exact dosya/fonksiyonlar;
- dokümantasyon iddiası ile source kanıtının ayrımı;
- kullanılan komutların bounded özeti;
- açık bilinmeyenler ve önerilen spike.

Muadil açık kaynak repo incelemeleri ayrı ve kanonik
[`muadil-proje-araştırmaları/`](../muadil-proje-araştırmaları/) klasöründe
tutulur. Bu dizin transcript spike ve diğer ürün araştırmaları içindir.

İlk beklenen çıktılar:

- açık kaynak video/transcript proje incelemesi;
- transcript spike örneklem ve ölçüm planı;
- spike sonuçları ve ADR-0002 kararı.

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

The command uses no cookie or proxy, runs providers sequentially, and writes
only VTT subtitles to a temporary directory. A 429 or block opens the affected
provider circuit while healthy jobs for another provider continue. The
deferred job is retried with one probe after cooldown. `yt-dlp` performs no
internal retry; the engine-owned harness controls pacing, retry, and cooldown.
Never commit raw `research/results/` files because they can contain video IDs.
