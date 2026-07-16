# Bizim İçin Benimseme Planı

## Hedef mimari bileşim

```text
Discovery
  YouTube Data API -------- primary public/custom playlist
  yt-dlp flat ------------- no-key fallback
  browser companion ------- Watch Later/private/ad-hoc intake

Transcript
  youtube-transcript-api -- direct provider candidate
  yt-dlp subtitle-only ---- direct provider candidate
  browser panel capture --- interactive recovery
  hosted adapter ---------- 1k-10k optional overflow
  ASR worker -------------- explicit opt-in exception

Knowledge
  Postgres FTS ------------ V1 search
  structured LLM ---------- one call, fixed taxonomy IDs
  taxonomy proposals ------ batch governance
```

## Şimdi doğrudan kullan

### `youtube-transcript-api`

Pinned Python dependency, dar adapter. Library exception'ları ortak error
taxonomy'ye map edilir. Primary olup olmadığı benchmark sonucudur.

### `yt-dlp`

Pinned CLI/package. İki ayrı adapter:

- `YtDlpFlatDiscoveryProvider`;
- `YtDlpSubtitleProvider`.

Subprocess timeout, temp directory, output limit, `YTDLP_NO_PLUGINS` ve version
capture zorunlu. Audio aynı adapter'da otomatik açılmaz.

### Postgres

Muadil projelerin SQLite/JSON/in-memory queue tasarımını taşımak yerine mevcut
spec'teki unique constraints, lease ve artifact provenance uygulanır.

## Seçici biçimde uyarla

### summarize

- attempted-provider diagnostics;
- positive/negative cache;
- transcript truncation guard;
- SPA page identity kontrolü;
- kapsamlı caption fixture/test matrisi.

MIT kod alınırsa third-party notice ve exact upstream commit kaydı gerekir.

### SubtideX

- transcript panel open/scroll/capture;
- MAIN-world player/Innertube erişimi;
- PO-token-aware fallback;
- content-script reinjection.

Bizim versiyonda CSV download yerine authenticated loopback import, modüler
selector katmanı ve otomatik DOM tests olur.

### mcptube

- tek structured knowledge extraction çağrısı;
- entity/topic timestamp contribution modeli;
- CLI/MCP thin-facade deseni.

Serbest topic yaratımı yerine taxonomy allowlist/proposal korunur.

### BiliSum

- captionsız video için isolated ASR subprocess;
- audio reuse, chunk, checkpoint ve retry;
- transcript snapshot sonra enrichment.

Bu faz V1 direct transcript başarısı ölçülmeden başlamaz.

## Yalnız ilham al, kod kopyalama

- `youtube-transcriber`: AGPL; extension fast path, queue UX ve MCP tools.
- `video-chapters-extension`: GPL; temiz domain/browser ayrımı.
- `youtube-summarizer`: lisans yok; playlist pagination ve kısmi başarı testleri.

## İlk implementasyon task sırası

1. Domain modelleri ve provider Protocol'ları.
2. Fake provider + Postgres state-machine/idempotency testleri.
3. `youtube-transcript-api` adapter.
4. `yt-dlp` subtitle-only subprocess adapter.
5. 30-video benchmark CLI ve fixture manifesti.
6. Provider decision ADR-0002.
7. Playlist discovery adapter'ları.
8. Thin browser companion proof-of-concept.
9. Structured enrichment/taxonomy.
10. Library UI ve full-text search.

Bu sıra, araştırmayı uygulama doğruluğuna çevirir; UI veya RAG acquisition
kararının önüne geçmez.

## Faz 0 benchmark'a eklenen testler

Muadil araştırması sonrası mevcut spike planına şunlar eklenmelidir:

- video süresine göre transcript truncation kontrolü;
- same-language manual/auto track ranking;
- rolling VTT caption dedup;
- SPA navigation'da eski video transcriptinin reddi;
- positive/negative cache ve TTL;
- `exp=xpe`/PO-token hata sınıfı;
- browser panel capture ile direct adapter hash/segment karşılaştırması;
- concurrency 1 ve 2'de upstream istek/başarı oranı;
- provider attempts ve source metrics çıktısı.

## Hosted provider kapısı

Hosted adapter yalnız şu koşullardan biri ölçülürse implement edilir:

- direct birleşik başarı oranı kabul eşiğinin altında;
- 1.000 video tahmini süre/operatör yükü kabul edilemez;
- block/circuit-breaker batchi sürekli durduruyor;
- tek seferlik 10.000 video migrasyonu zaman kısıtlı.

Önce 30 ortak video, sonra 100 video trial. Vendor response canonical modelden
farklıysa adapter normalize eder; domain katmanı vendor bilmez.

## Lisans/attribution kaydı

| Proje | Kod reuse politikası |
|---|---|
| summarize | MIT notice ile seçici mümkün |
| SubtideX | MIT notice ile seçici mümkün |
| youtube-transcript-api | dependency, MIT attribution |
| yt-dlp | dependency/tool, Unlicense kaydı |
| BiliSum | seçici MIT mümkün, ASR fazında |
| mcptube | lisans dosyası doğrulanmadan kopyalama yok |
| youtube-transcriber | AGPL kod kopyalama yok |
| video-chapters-extension | GPL kod kopyalama yok |
| youtube-summarizer | lisans yok, kod kopyalama yok |

## Son karar

Fork değil composable adapter mimarisi. V1'in ayırt edici değeri transcript
çekmenin kendisi değil; provider dayanıklılığı, restartable 10k batch,
provenance, kontrollü taksonomi ve portföy seviyesinde test/benchmark olacaktır.
