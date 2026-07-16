# GitNexus Yapısal Analizi

> Durum: **İlk beş reponun tarihsel analizi.** Dokuz repo ile yenilenen karar ve
> source inspection raporları
> [muadil-proje-araştırmaları](../muadil-proje-araştırmaları/) altındadır.

- Tarih: 2026-07-16
- Araç: GitNexus `1.6.9`
- Araştırmacı: Goose `deepseek-v4-flash`, Codex review
- Kaynaklar: `/tmp/video-library-oss-research-20260716/repos`

İkinci, temiz kontekstli Goose görevi beş klonu GitNexus ile indeksledi. İlk
araştırma turundaki "GitNexus kullanılamadı" sonucu araç yokluğundan değil,
turun aracı çağırmamasından kaynaklanıyordu.

## İndeks sonucu

| Repo | HEAD | Node | Edge | Flow | Süre |
|---|---|---:|---:|---:|---:|
| `yt-dlp` | `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8` | 16.729 | 60.006 | 300* | 12,9 sn |
| `youtube-transcript-api` | `72d79711ec4db95262660029b4d63298b0820502` | 381 | 679 | 9 | 5,6 sn |
| `mcptube` | `e619bc1c0ab425ecb7b214819b9f434fdf4809a3` | 1.144 | 1.928 | 85 | 6,8 sn |
| `BiliSum` | `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f` | 5.246 | 16.287 | 300* | 13,2 sn |
| `framedex` | `9afc678753f330d0dcf0901f2676fa78920b2552` | 1.034 | 1.610 | 24 | 6,7 sn |

`*` GitNexus 300-flow sınırına ulaştı; bu iki repoda akış kapsamı tam değildir.
Tüm indekslemeler başarılıdır.

## Merkezi akışlar

### `yt-dlp`

- `yt_dlp/extractor/youtube/_video.py::_SUBTITLE_FORMATS`
- `yt_dlp/extractor/youtube/_base.py::YoutubeBaseInfoExtractor._extract_response`
- `yt_dlp/utils/_utils.py::RetryManager`
- `yt_dlp/downloader/fragment.py::FragmentFD.download_fragment`

Graph, subtitle edinmenin genel retry/downloader altyapısına bağlı olduğunu;
library idempotency veya LLM katmanı bulunmadığını doğruladı. Bu nedenle yt-dlp
yalnız acquisition adapter'ı olarak tutulmalıdır.

### `youtube-transcript-api`

- `youtube_transcript_api/_api.py::YouTubeTranscriptApi`
- `youtube_transcript_api/_transcripts.py::TranscriptListFetcher._fetch_captions_json`
- `youtube_transcript_api/_transcripts.py::TranscriptList`
- `youtube_transcript_api/proxies.py::ProxyConfig.retries_when_blocked`

Graph, tek-video transcript akışının küçük ve ayrık olduğunu gösterdi. Proxy
mekanizmasının bulunması onu bizim varsayılanımız yapmaz; yalnız upstream hata
yüzeyinin bir parçasıdır.

### `mcptube`

- `src/mcptube/service.py::McpTubeService.add_video`
- `src/mcptube/ingestion/youtube.py::YouTubeExtractor._extract_transcript`
- `src/mcptube/wiki/extractor.py::KnowledgeExtractor.extract`
- `src/mcptube/wiki/engine.py::WikiEngine.ingest_video`
- `src/mcptube/storage/sqlite.py::SQLiteVideoRepository.exists`
- `src/mcptube/storage/vectorstore.py::ChromaVectorStore`

Bu proje hedefimize en yakın yapısal akışı gösteriyor: extraction → storage →
classification → wiki enrichment. Duplicate kontrolü vardır, fakat video-ID
ön sorgusu Postgres constraint/lease yerine geçmez. Chroma desteği de bulunur;
MVP seçimimiz değildir.

### `BiliSum`

- `packages/core/src/video_sum_core/pipeline/real.py::RealPipelineRunner._run_from_url`
- aynı dosyada `_should_retry_transcription` ve
  `_should_retry_llm_transport_error`
- `apps/service/src/video_sum_service/integrations.py::fetch_bilibili_subtitle`

`_run_from_url` probe → audio → transcribe → summarize → görsel not → transcript
export → sonuç export akışını merkezileştirir. Bizim servis bu geniş akıştan
yalnız provider sınırı ve hata/retry ayrımını almalıdır; audio/ASR ve görsel
notlar MVP'ye taşınmaz.

### `framedex`

- `src/framedex/index_videos.py::transcribe_audio_whisperx`
- `src/framedex/pipeline.py::describe_frames_cli`
- `src/framedex/query.py::matches`
- `src/framedex/runner.py::record_result`

Framedex subtitle adapter'ı kullanmaz; local medya üzerinde WhisperX ASR ve
vision analizi yapar. Bu, önceki çapraz karşılaştırmadaki "üç proje de yt-dlp
ile subtitle alıyor" genellemesini düzeltir.

## GitNexus sınırlamaları

- Çok repo indeksliyken sorgu `--repo` ile açıkça scope edilmelidir.
- `context` bazı sembollerde tam UID ister; yalnız metod adı yeterli olmayabilir.
- 300-flow sınırı büyük repolarda kısmi görünüm yaratır.
- "idempotency" gibi domain kavramları isimlendirme açık değilse graph query'de
  kaçabilir; constraint ve testler ayrıca source inspection ister.
- Cross-repo sentez otomatik değildir; sonuçlar manuel karşılaştırılmıştır.

## Mimari karara etkisi

Yapısal analiz ilk tasarımı değiştirmedi, fakat sınırları güçlendirdi:

1. acquisition adapter'ları enrichment ve storage'dan ayrılmalı;
2. `mcptube`un tek-geçişli knowledge extraction fikri yararlı, serbest wiki
   taksonomisi yerine bizim ID allowlist/proposal kontratımız kullanılmalı;
3. retry provider/hata sınıfına özgü olmalı;
4. idempotency upstream projelerden kopyalanmamalı, Postgres'te atomik olmalı;
5. ASR ve vision kanalları açıkça sonraki faz olarak kalmalı.
