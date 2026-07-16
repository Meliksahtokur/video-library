# Video Library — Kanonik Ürün ve Teknik Spec

- Sürüm: `0.1-draft`
- Tarih: 2026-07-16
- Hedef: kişisel kullanım, açık kaynak portföy kalitesi, 10.000 videoluk
  yeniden başlatılabilir batch'e büyüyebilen mimari
- Kanonik durum: ürün ve sistem sınırı sabit; transcript provider sırası Faz 0
  spike sonucunu bekliyor

Bu dosya ürünün kanonik spec'idir. Alt dokümanlar kararların gerekçesini ve
araştırma kanıtlarını taşır. Çelişki halinde bu spec'in açıkça karara bağladığı
konular esas alınır; `Proposed` ADR'ler karar verilmiş sayılmaz.

## 1. Problem

Seçili YouTube videoları playlistlerde birikiyor fakat tekrar bulunması,
karşılaştırılması ve bilgiye dönüştürülmesi zor. Ürün bir **altyazı
kütüphanesi motorudur**; sistem:

1. şahsi listeler, yayıncı playlistleri, bir kanalın tüm videoları, link
   listeleri veya doğrudan kullanıcı eyleminden video keşfetmeli;
2. medya indirmeden, topluca, var olan timestamp'li transcripti edinmeli;
3. videoyu bir kez özetleyip kontrollü taksonomiyle sınıflandırmalı;
4. sonucu aranabilir, filtrelenebilir ve kaynak timestamp'ine dönebilen kişisel
   kütüphanede saklamalıdır.

Edinilen bilginin ikinci hayatı (vektörleştirme, proje başına `.md`
anayasa/mimari karar çıktıları, lokal bilgi kütüphanesi) V1 kapsamı değildir;
`D-007` altında motor sağlamlaştıktan sonra karara bağlanır.

## 2. Ürün ilkeleri

- **Kişisel-first, ölçeklenebilir:** İlk deploy tek kullanıcı ve tek worker;
  veri modeli ile job protokolü 10.000 videoluk batch'e uygun.
- **Transcript-first:** Video/audio indirme normal yol değildir.
- **Program fetch eder, LLM yorumlar:** LLM discovery, scraping ve retry kararı
  vermez.
- **Bir video bir kez işlenir:** Playlist membership ile video kimliği ayrıdır.
- **Kanıt korunur:** Özet ve sınıflandırmalar timestamp'li transcript
  segmentlerine bağlanır.
- **Provider bağımsızlığı:** Undocumented upstream tek kalıcı bağımlılık olmaz.
- **Portfolio kalitesi:** Reproducible kurulum, testler, benchmark, ADR ve
  gözlemlenebilirlik ürünün parçasıdır.

## 3. Kapsam

### V1 kapsamında

- Konfigüre edilmiş YouTube playlistlerini tarama.
- Kanal kaynağı: bir kanalın tüm videolarını uploads playlist'i üzerinden
  tarama (kanal, `source_type=channel` olan playlist'e normalize edilir).
- Tek video URL/ID importu ve dosyadan toplu link importu (`ingest --file`).
- Browser extension veya manuel transcript importu için güvenli ingest yüzeyi.
- Manual ve auto-generated transcript edinme.
- Timestamp segmentlerini ve provider provenance'ını saklama.
- Tek structured LLM çağrısıyla özet + sınıflandırma.
- Mevcut taxonomy ID allowlist'i ve proposal kuyruğu.
- Playlist, konu, içerik türü, seviye, amaç ve dil filtreleri.
- Postgres full-text search.
- Restartable jobs, bounded retry ve temel ölçümler.

### V1 dışında

- YouTube hesabını otomatik yöneten browser/cookie botu.
- Transcript veya medya yeniden dağıtımı.
- Varsayılan audio download/ASR.
- Her video için çoklu agent tartışması.
- İlk günden vector-only arama.
- Çok kullanıcılı SaaS billing/tenant sistemi.

## 4. Kaynak girişleri

```text
                     VIDEO LIBRARY INTAKE

    Playlist / kanal (uploads)   Browser extension        CLI/API
    YouTube Data API / flat      Add to Library           URL/ID veya --file
            |                           |                      |
            +---------------------------+----------------------+
                                        |
                                        v
                              normalize video_id
                                        |
                                        v
                          videos + playlist_videos upsert
```

Kurallar:

- Public/custom playlist metadata'sında ilk tercih resmi YouTube Data API'dir.
- Kanal kaynağı ayrı bir kavram değildir; kanalın uploads playlist'i
  (`UU...`) olarak normalize edilir ve playlist akışıyla aynı yoldan taranır.
- Şahsi/private playlist için OAuth opsiyonel adapter olabilir; OAuth
  kurulmadan şahsi listeler browser/manuel export importuyla girer.
- Link listesi importu (`--file`) her satırdaki URL/ID'yi normalize edip aynı
  upsert/job yoluna sokar; toplu import idempotenttir.
- `Watch Later` resmi API'den okunamadığı için desteklenmiş kaynak sayılmaz;
  browser extension veya doğrudan URL importu kullanılır.
- API key/OAuth istemeyen discovery fallback'i `yt-dlp --flat-playlist`
  adapter'ıdır; resmi API ile aynı doğruluk garantisi varsayılmaz.

## 5. Uçtan uca iş akışı

```text
[sync/import]
     |
     v
discovered
     |
     v
transcript_pending
     |
     +--> direct transcript adapter A
     |          |
     |       found? ------ yes -------+
     |          | no/block            |
     +--> direct transcript adapter B  |
     |          |                      |
     |       found? ------ yes -------+
     |          | no/token-gated       |
     +--> browser/manual import inbox  |
     |          |                      |
     |       supplied? ---- yes -------+
     |          | no                   |
     +--> needs_transcript             |
                |                      |
                +-- opt-in ASR --------+
                                       |
                                       v
                              normalize + hash
                                       |
                                       v
                              transcript_ready
                                       |
                          artifact cache key exists?
                              | yes          | no
                              v              v
                           complete   enrichment_pending
                                             |
                                             v
                                  structured LLM output
                                             |
                                             v
                              schema + taxonomy validation
                                   | valid        | invalid
                                   v              v
                              artifact save   one repair max
                                   |              |
                                   +------> complete/failed
```

Transcript adapter A/B sırası konfigürasyondur ve Faz 0 ölçümü tamamlanmadan
spec'te sabitlenmez. İlk adaylar `youtube-transcript-api` ve subtitle-only
`yt-dlp`dir.

## 6. Bileşenler

### Discovery

`DiscoveryProvider` playlist/video metadata'sını ortak modele çevirir:

```python
class DiscoveryProvider(Protocol):
    async def list_playlist(
        self,
        playlist_ref: str,
        cursor: str | None,
    ) -> DiscoveryPage: ...
```

Provider'lar:

- `youtube_data_api`
- `yt_dlp_flat`
- `manual_or_extension`

### Transcript acquisition

```python
class TranscriptProvider(Protocol):
    async def fetch(
        self,
        video_id: str,
        preferred_languages: list[str],
    ) -> TranscriptResult: ...
```

`TranscriptResult`:

- `status`: `found | not_found | retryable_error | terminal_error`
- `provider`, `provider_version`
- `language`, `is_generated`
- `segments[]`: `start_ms`, `duration_ms`, `text`
- `retrieved_at`, `transcript_hash`
- bounded/redacted provider metadata
- normalize error class

### Storage ve jobs

Postgres hem truth store hem düşük/orta hacimli job queue'dur. İş alma
`FOR UPDATE SKIP LOCKED`, süreli lease ve attempt bütçesiyle yapılır. Unique
constraint'ler uygulama öncesi duplicate kontrolünün yerini alır.

### Enrichment

LLM inputu normalize transcript, video metadata, aktif taxonomy node'ları ve
JSON schema'dır. Tek çağrı şu artifact'ı üretir:

- kısa/ayrıntılı özet;
- topic node ID'leri;
- content type, level, purpose ve language;
- entity/keyword;
- timestamp evidence;
- mevcut node'a uymayan içerik için taxonomy proposal.

## 7. CLI kontratı

İsimler V1 için hedef kontrattır:

```text
video-library playlist add URL_OR_ID [--provider auto]
video-library channel add URL_OR_ID [--provider auto]
video-library playlist list
video-library sync --once [--playlist ID]
video-library ingest URL_OR_ID... [--file LINKS_FILE]
video-library transcript import VIDEO_ID FILE --format json|vtt|srt|text
video-library worker --once [--queue transcript|enrichment] [--max-jobs N]
video-library benchmark transcript --manifest FILE
video-library taxonomy proposals list
video-library taxonomy proposals review
video-library serve [--host 127.0.0.1] [--port 8788]
```

MVP timer sırası:

```text
video-library sync --once
video-library worker --once --queue transcript --max-jobs 50
video-library worker --once --queue enrichment --max-jobs 20
```

## 8. Fonksiyonel gereksinimler

- `FR-001`: Aynı YouTube video ID'si birden fazla playlistte tek `videos`
  satırına bağlanır.
- `FR-002`: Playlistten kaldırılan membership `removed` olur; video silinmez.
- `FR-003`: Transcript timestamp segmentleri, dil ve manual/generated bilgisi
  korunur.
- `FR-004`: `not_found`, block/rate-limit, auth, parse ve network hataları
  ayrıştırılır.
- `FR-005`: Transcript hash değişmedikçe enrichment çağrısı tekrarlanmaz.
- `FR-006`: LLM yalnız verilen taxonomy ID'lerini seçebilir.
- `FR-007`: Uymayan kavram node yaratmaz, proposal üretir.
- `FR-008`: Her artifact model, provider, prompt/schema/taxonomy sürümü ve input
  hash taşır.
- `FR-009`: Kullanıcı timestamp linkiyle özgün videodaki ana dönebilir.
- `FR-010`: Browser/manual import aynı normalize/job pipeline'ına girer.
- `FR-011`: Kanal kaynağı uploads playlist'ine normalize edilir; kanal ve
  playlist taraması aynı sync/membership yolunu kullanır.
- `FR-012`: Dosyadan toplu link importu idempotenttir; aynı dosya ikinci kez
  verildiğinde duplicate video veya job oluşmaz.
- `FR-013`: Transcript edinme hiçbir kaynak türünde video/audio medya dosyası
  indirmez; subtitle-only akış tüm toplu işlemlerde geçerlidir.

## 9. Non-functional gereksinimler

- `NFR-001`: Tüm işler idempotent ve process restartından sonra devam edebilir.
- `NFR-002`: 10.000 videoluk backlog tek komutla değil, bounded batch ve
  resumable job'larla tamamlanabilir.
- `NFR-003`: Global ve provider bazlı concurrency/rate-limit konfigüre edilir.
- `NFR-004`: Bir provider arızası diğer provider ve videoları durdurmaz.
- `NFR-005`: Secret/cookie/transcript metni loglara sızmaz.
- `NFR-006`: Browser import endpoint'i loopback + token korumalıdır.
- `NFR-007`: Testler dış ağ olmadan fixture/fake provider ile koşabilir.
- `NFR-008`: Canlı provider testleri ayrı, açık opt-in test grubudur.
- `NFR-009`: Full-text arama baseline'ı ölçülmeden vector DB zorunlu olmaz.
- `NFR-010`: CI lint, type-check, unit/integration test ve migration check koşar.

## 10. Ölçek kademeleri

### 0-100 video

- Tek worker, concurrency `1`.
- systemd timer/cron.
- Direct transcript adapter + fallback.
- Postgres, full-text, tek LLM provider.

### 100-1.000 video

- Restartable batch manifest.
- Transcript concurrency ölçüme göre `1-3`.
- Provider circuit breaker ve günlük istek bütçesi.
- LLM concurrency/maliyet bütçesi ayrı.
- Browser/manual recovery kuyruğu.

### 1.000-10.000 video

- Birden fazla worker mümkün, fakat origin/provider concurrency merkezi policy
  ile sınırlı.
- Hosted transcript API adapter'ı ve/veya izinli ASR pool'u değerlendirilir.
- Batch başına checkpoint, hata örnekleme ve başarısızlık raporu.
- Artifact/token/storage metrikleri ve maliyet tahmini zorunlu.
- Postgres job tablosu ölçülmüş darboğaz olmadan başka queue'ya taşınmaz.

10.000 video hedefi, 10.000 isteği aynı anda göndermek anlamına gelmez;
güvenli, durdurulabilir ve günler içinde tamamlanabilen batch anlamına gelir.

## 11. Acceptance kapıları

### Gate 0 — Araştırma

- Muadil projeler kaynak kod/GitNexus ile karşılaştırılmış.
- Kullanılabilecek kodların lisansı kaydedilmiş.
- Hosted API ve browser yaklaşımı ayrı tabloda değerlendirilmiş.
- Ürün-ölçeği en yakın rakip (`tldw_server`) fiilen denenmiş ve build/adopt
  kararı ADR-0005'te kayda geçmiş.

### Gate 1 — Transcript spike

- 30 video fixture manifesti dondurulmuş.
- İki direct adapter concurrency `1` ve temkinli `2` ile ölçülmüş.
- Browser import en az 5 problemli videoda denenmiş.
- Provider sırası, retry ve kullanım politikası ADR-0002'de kabul edilmiş.

### Gate 2 — Core

- Migration, constraints, state machine ve fake-provider testleri yeşil.
- Aynı playlist/video/job tekrarı duplicate üretmiyor.

### Gate 3 — Enrichment

- Aynı transcript hash'i ikinci LLM çağrısı üretmiyor.
- Uydurma taxonomy ID kalıcılaşmıyor.
- Artifact provenance eksiksiz.

### Gate 4 — Portfolio release

- Temiz kurulum dokümanı ve demo fixture'ı.
- CI yeşil, benchmark raporu yayımlanmış.
- Mimari/ADR/tehdit modeli güncel.
- Ekran görüntüsü veya kısa demo.
- Remote/push/release kullanıcı onayından sonra.

## 12. Açık kararlar

- `D-001`: Direct transcript provider sırası.
- `D-002`: Unofficial adapter politikası A/B/C.
- `D-003`: V1 UI: server-rendered web mi, Streamlit mi?
- `D-004`: İlk hosted transcript provider adapter'ı eklenmeli mi?
- `D-005`: Açık kaynak lisansı.
- `D-006`: ~~Build vs adopt~~ — **karara bağlandı (2026-07-16):** build;
  kapsam netleşmesiyle ADR-0005 `Accepted/B`. Hiçbir mevcut ürün subtitle-only
  toplu edinme + kontrollü taksonomi motorunu vermiyor.
- `D-007`: Bilgi çıkış katmanı (V2): pgvector mü, proje başına `.md`
  anayasa/mimari karar çıktısı mı, lokal kütüphane/export mü? Motor
  sağlamlaşmadan karar verilmez. **Eğilim (2026-07-16): bu katman adopt,
  build değil.** Markdown kütüphanesini tüketen olgun hazır araçlar
  doğrulandı (AnythingLLM MIT 63k★, Open WebUI 145k★, Khoj AGPL 35k★,
  basic-memory MCP); motorun tek taahhüdü temiz `.md` export kontratıdır.

## 13. İlgili dokümanlar

- [Mimari](docs/architecture.md)
- [Acquisition ve ölçek](docs/acquisition-and-scale-strategy.md)
- [Transcript politikası](docs/transcript-acquisition.md)
- [Veri modeli](docs/data-model.md)
- [Taksonomi](docs/taxonomy.md)
- [Güvenlik ve gizlilik](docs/security-and-privacy.md)
- [Portfolio kalite standardı](docs/portfolio-quality.md)
- [Yol haritası](docs/roadmap.md)
- [Muadil proje araştırmaları](muadil-proje-araştırmaları/)
