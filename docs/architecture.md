# Mimari

## 1. Sistem sınırı

`video-library`, seçili YouTube playlistlerini kaynak olarak izleyen bağımsız
bir ingestion ve enrichment servisidir. Dış sistemlerle ilişkisi şöyledir:

```text
YouTube Data API / yt-dlp flat     Browser companion / CLI import
                 \                         /
                  \                       /
                   ---- discovery/intake ----
                              |
                              v
                      Postgres + jobs <------ library UI / CLI
                              ^
                              |
                   transcript -> enrichment
                     adapters    structured LLM
```

`tools-bank` bu akışın parçası değildir. Kod araştırması, implementasyon ve
review için kullanılabilir; production executor, scheduler veya event bus
değildir. `is-motoru` da bağımlılık değil, yalnız desen kaynağıdır.

## 2. Bileşenler

### `sync-playlists`

- Konfigüre edilen playlistleri sayfalar halinde tarar.
- Video metadata'sını upsert eder.
- `playlist_videos` membership durumunu günceller.
- Yeni veya transcript'i eksik videolar için idempotent iş yaratır.
- Playlistten çıkarılan videoyu silmez; membership'i `removed` yapar.
- `Watch Later` resmi API'den okunamadığı için browser/manuel importla
  tamamlanır.

### Browser companion

- Mevcut YouTube sayfasından video ID/URL'yi loopback ingest endpoint'ine yollar.
- Direct adapter'ın alamadığı transcripti görünür transcript panelinden
  timestamp segmentleriyle yakalayabilir.
- Cookie veya hesap credential'ını servise göndermez.
- Headless crawler değil, kullanıcı tetikli recovery/intake yüzeyidir.

### Worker

Başlangıçta tek process ve `--once` modu yeterlidir. Postgres'ten lease alır,
işi yürütür ve sonucu atomik biçimde kapatır. İş türleri:

- `fetch_transcript`
- `enrich_video`
- ileride `index_chunks`

Bir çalışma sınırlı sayıda iş aldıktan sonra çıkar. systemd timer veya cron
worker'ı yeniden çağırır. Böylece ayrı daemon/supervisor gerekmez.
10.000 videoluk batch aynı protokolde birden fazla worker'la yürüyebilir; global
ve provider bazlı concurrency policy origin yükünü sınırlar.

### Transcript adapter'ları

Tek bir provider'a bağımlı olmayan protokol uygularlar. Çıktı; dil, manual/auto
bilgisi, segment timestamp'leri, ham metin hash'i ve provider kanıtını taşır.
Detaylar [transcript edinme dokümanında](transcript-acquisition.md).

### Enrichment

Transcript normalize edilir ve hash'lenir. Hash, prompt/schema sürümü ve
taxonomy sürümüyle aynı artifact zaten varsa LLM çağrısı yapılmaz. Aksi halde
tek structured-output çağrısı şu çıktıları üretir:

- kısa ve ayrıntılı özet;
- konu ağacı node ID'leri;
- içerik türü, seviye, amaç ve dil;
- açık uçlu entity/keyword listeleri;
- taxonomy proposal adayları;
- güven ve kanıt timestamp'leri.

Şema doğrulaması ve category-ID kontrolü uygulama katmanında deterministik
olarak yapılır.

## 3. Durum makinesi

```mermaid
stateDiagram-v2
    [*] --> discovered
    discovered --> transcript_pending
    transcript_pending --> transcript_ready
    transcript_ready --> enrichment_pending
    enrichment_pending --> complete

    transcript_pending --> needs_transcript
    transcript_pending --> retryable
    enrichment_pending --> retryable
    retryable --> transcript_pending
    retryable --> enrichment_pending
    transcript_pending --> failed_terminal
    enrichment_pending --> failed_terminal
```

`retryable` tek başına sonraki hedefi kaybetmemelidir; job satırı `job_type` ve
`retry_at` taşıdığı için doğru aşamaya geri döner. `needs_transcript`, otomatik
provider zincirinin tükendiği ve manuel import ya da opt-in ASR gerektiği
anlamına gelir.

## 4. Tetikleme modeli

MVP'de push trigger ana mekanizma yapılmaz. Playlist membership için basit,
gözlenebilir polling daha güvenlidir:

1. `sync-playlists --once` günde iki kez;
2. ardından `worker --once --max-jobs N`;
3. başarısız işler `retry_at` zamanı geldiğinde sonraki turda alınır.

Manuel `POST /ingest`, browser companion veya UI tetikleyicisi aynı use-case
katmanını çağırır. Trigger bir optimizasyondur; periyodik tarama doğruluk ağı
olarak kalır.

## 5. İdempotency ve concurrency

- `videos.youtube_video_id` unique.
- `playlist_videos(playlist_id, video_id)` unique.
- `transcripts(video_id, language, provider, transcript_hash)` unique.
- `artifacts(video_id, artifact_type, input_hash, prompt_version,
  taxonomy_version)` unique.
- Aktif job için mantıksal unique key: `(job_type, subject_type, subject_id,
  input_hash)`.
- İş alma `FOR UPDATE SKIP LOCKED` ve süreli lease ile yapılır.
- Upsert ve "yeni mi?" kararı tek Postgres statement/transaction içinde
  çözülür; önce sorgula sonra insert yarışına güvenilmez.

## 6. LLM yük politikası

LLM keşif, indirme, retry veya basit dil/provider kararlarında kullanılmaz.
Yalnız transcript hazır olduğunda içerik yorumlar. Maliyeti azaltan kapılar:

1. transcript hash değişmediyse çağrı yok;
2. kısa/boş/kalitesiz transcript deterministik olarak reddedilir;
3. özet ve sınıflandırma tek çağrıda;
4. çıktı JSON schema ile sınırlandırılır;
5. taxonomy proposal'ları tek tek güçlü modele gönderilmez; batch review edilir;
6. yalnız uzun transcriptlerde deterministik chunk + map/reduce devreye girer.

## 7. Gözlemlenebilirlik

İlk sürümde `sync_runs`, `jobs` ve yapılandırılmış loglar yeterlidir. Temel
ölçümler: keşfedilen video, transcript başarı oranı/provider, retry nedeni,
LLM çağrısı ve tokenı, artifact cache hit, toplam gecikme.

İleride event kayıtları `video.discovered`, `transcript.ready` ve
`summary.done` adlarıyla eklenebilir. Bu olaylar observability/outbox içindir;
executor değildir.
