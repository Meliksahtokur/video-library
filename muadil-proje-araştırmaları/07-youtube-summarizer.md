# jaye773/youtube-summarizer

- URL: https://github.com/jaye773/youtube-summarizer
- Branch/HEAD: `main` / `c6d03031004c3431a8911dcaae9ae232285d7f5b`
- İncelenen commit tarihi: 2026-02-15
- Lisans: repo kökünde lisans bulunamadı
- Stack: Python/Flask, YouTube Data API, youtube-transcript-api, thread workers
- GitNexus: 2.632 node, 4.944 edge, 107 cluster, 107 flow
- Yaklaşık test dosyası: 39; 1 CI workflow

## Gerçek akış

```text
playlist URL
    -> YouTube Data API playlistItems.list(maxResults=50)
    -> her video için metadata
    -> youtube-transcript-api get_transcript
    -> LLM summary
    -> JSON summary cache
    -> SSE progress
```

Kaynak kanıtı:

- `youtube_helpers.py::get_videos_from_playlist`
- `youtube_helpers.py::get_video_details`
- `youtube_helpers.py::get_transcript`
- `app.py::_process_playlist_url`
- `worker_manager.py::WorkerThread`
- `job_models.py::ProcessingJob`
- `cache.py`

## Güçlü yanlar

- Playlist pagination ve 50'li metadata batching.
- Private/deleted videoları playlist döngüsünde izole etme.
- Video, playlist ve batch job ayrımı.
- Progress/SSE ve playlist bazlı kullanıcı geri bildirimi.
- Timeout/5xx retry ile 403/404 non-retry ayrımı.
- Fallback ve worker senaryoları için testler.

## Kritik eksikler

- `youtube-transcript-api==1.1.0` eski API kontratına bağlı.
- Transcript düz metne birleştiriliyor; timestamp/manual-auto provenance
  kayboluyor.
- Cache key/usage farklı kod yollarında tutarsız; transcript hash ve prompt
  version yok.
- JSON dosya cache'i concurrent worker ve 10.000 video için uygun değil.
- Thread/job state kalıcı değil; process restartında güvenilir resume yok.
- Playlist loop'u kaynakta seri.
- Lisans yok; kod kopyalanamaz veya dağıtılamaz kabul edilmelidir.

## Bizim için alınacaklar

Kod değil şu acceptance/test fikirleri:

- playlist sayfalama;
- private/deleted video kısmi başarısı;
- progress eventleri;
- video/playlist/batch ayrımı;
- metadata'yı 50 ID ile batch fetch etmek.

## Hüküm

Playlist UX ve hata senaryosu referansı. Lisans ve persistence tasarımı nedeniyle
doğrudan kullanım/kod reuse yok.
