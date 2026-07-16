# Acquisition ve Ölçek Stratejisi

Bu doküman playlist/video keşfi ile transcript edinmeyi ayrı problemler olarak
ele alır. Bir yöntemin playlist listesi verebilmesi, üçüncü taraf transcript
indirebildiği anlamına gelmez.

## 1. Discovery seçenekleri

### YouTube Data API

Public/custom playlistler için en kararlı metadata yoludur.
`playlistItems.list` çağrısı 1 kota birimi ve sayfa başına en fazla 50 öğedir.
Varsayılan toplam kota 10.000 birim/gündür. Public veri API key ile, private
kullanıcı verisi OAuth ile alınır.

Kaynaklar:

- https://developers.google.com/youtube/v3/docs/playlistItems/list
- https://developers.google.com/youtube/v3/getting-started#quota

Sınırlar:

- `Watch Later` öğeleri API'den alınamaz.
- Private playlist OAuth kurulumu ve token yaşam döngüsü gerektirir.
- Captions API discovery API'sinden farklı permission/kota yüzeyidir.

### `yt-dlp --flat-playlist`

API key istemeden playlist/video ID ve temel metadata çıkarabilir. Resmi API
adapter'ına fallback olabilir. Avantajı tek dependency ile YouTube extractor
ekosisteminden yararlanması; riski undocumented web/Innertube davranışına ve
upstream değişikliklerine bağlı olmasıdır.

### Browser extension / manuel import

Watch Later, private akış veya tekil video için en iyi kişisel giriş kapısıdır.
Extension yalnız video ID/URL gönderebilir; transcripti de elde edebiliyorsa
aynı istekte segmentleri iletebilir.

## 2. Transcript seçenekleri

| Yöntem | Otomasyon | Bulk | Güçlü yanı | Temel risk | Önerilen rol |
|---|---:|---:|---|---|---|
| Official Captions API | yüksek | düşük | resmi kontrat | download için video edit izni, 200 kota | yalnız sahip olunan video |
| `youtube-transcript-api` | yüksek | orta | hafif, timestamp, manual/auto | undocumented API, IP/block, PO token | direct adapter adayı |
| `yt-dlp` subtitle-only | yüksek | orta | geniş extractor, çok dil, playlist | ağır dependency, block/PO token | direct adapter adayı/fallback |
| Kendi `captionTracks` adapter'ımız | yüksek | orta | en küçük kontrol yüzeyi | bakım yükü ve kırılganlık bize ait | spike/research, ilk tercih değil |
| Browser extension DOM | kullanıcı tetikli | düşük | gerçek tarayıcı/UI, token-gated durumda işe yarayabilir | DOM drift, unattended değil | recovery + Add to Library |
| Headless browser | yüksek | düşük/orta | UI/session davranışı | ağır, selector/cookie kırılganlığı | ana yol değil |
| Hosted transcript API | yüksek | yüksek | IP/anti-block operasyonunu vendor taşır | maliyet, vendor lock-in, veri/politika | 1k-10k opsiyonel adapter |
| Audio + local/cloud ASR | yüksek | yüksek* | caption olmayan videoyu kapsar | medya erişimi, maliyet, süre | açık opt-in son çare |

`*` ASR ölçeği transcript fetch ölçeği değildir; ses edinme ve compute ayrı
darboğazlardır.

Official captions referansı:

- `captions.list`: 50 birim ve OAuth
- `captions.download`: 200 birim ve videoyu düzenleme izni
- https://developers.google.com/youtube/v3/docs/captions/list
- https://developers.google.com/youtube/v3/docs/captions/download

## 3. Direct HTTP gerçeği

`youtube-transcript-api` headless browser çalıştırmaz. Watch HTML'ini alır,
Innertube anahtar/context bilgisini kullanarak player verisini ister,
`captionTracks` URL'sini bulur ve transcript payload'ını doğrudan indirir.
Bu hızlıdır fakat YouTube web client'ının undocumented yüzeyidir.

Benzer bir akışı sıfırdan yazmak mümkündür; ilk sürümde bakım maliyeti nedeniyle
mevcut adapter'ın arkasında tutulmalıdır. Kendi adapter'ımız ancak:

- iki kütüphanenin aynı hata yüzeyinde başarısız olduğu;
- farklı client/context ile anlamlı başarı kazancı ölçüldüğü;
- fixture ve canlı contract testleri yazılabildiği

durumda eklenir.

## 4. `yt-dlp` concurrency açıklaması

`yt-dlp` bir çalıştırmada birden fazla subtitle dili seçebilir:
`--sub-langs "tr,en.*,de"` veya `--sub-langs all`. `--write-subs` ve
`--write-auto-subs` manual/auto track'leri kontrol eder; `--skip-download`
medya dosyasını indirmez.

`--concurrent-fragments` değerinin varsayılan `1` olması subtitle veya playlist
video sayısı limiti değildir; DASH/HLS medya fragmentleri içindir. Tek CLI
processinde yüksek seviyeli video/subtitle işleri genellikle seri kalır.
Uygulama worker pool ile paralellik ekleyebilir, fakat YouTube originine giden
concurrency ölçülmeden artırılmaz.

Resmi seçenek referansı: https://github.com/yt-dlp/yt-dlp

## 5. Browser companion tasarımı

Headless bot yerine küçük Manifest V3 extension önerilir:

```text
YouTube watch page
      |
      +--> Add to Library: video_id + canonical URL
      |
      +--> Capture Transcript:
              1. player caption data varsa kullan
              2. transcript panelini aç
              3. virtualized segmentleri scroll/read
              4. timestamp segmentlerini localhost'a gönder
```

Local servis:

- yalnız `127.0.0.1` dinler;
- pairing token ister;
- origin allowlist ve boyut sınırı uygular;
- ham cookie kabul etmez;
- importu normal `transcript_pending/ready` pipeline'ına sokar.

Bu desenin açık kaynak örneği:
https://github.com/yniijia/SubtideX

## 6. Hosted API ve MCP ayrımı

MCP bir erişim sağlayıcısı değil, araç kontratıdır. Bir MCP server
`get_transcript(video_id)` sunabilir; arkasında yine direct adapter, hosted API
veya ASR vardır. Ölçek ve block sorununu MCP çözmez.

Hosted transcript hizmetleri 10.000 videoluk tek seferlik veya periyodik batch
için değerlendirilebilir. Değerlendirme kriterleri:

- manual/auto transcript ve dil seçimi;
- timestamp segmentleri;
- playlist/batch endpoint'i;
- async job/webhook;
- rate limit ve retry header'ları;
- hata taksonomisi;
- veri saklama/retention;
- fiyat ve başarısız isteğin ücretlendirilmesi;
- export ve vendor değiştirme kolaylığı.

`youtube-transcript-api` projesi hosted alternatif olarak SerpAPI,
TranscriptAPI, Supadata ve DumplingAI bağlantıları listeler; bunlar henüz bu
proje tarafından doğrulanmış veya seçilmiş değildir.

## 6b. Karar — ölçek eşiği stratejisi (2026-07-16, mutabık)

DIY vs dış servis sorusu "ya/ya da" değil **"önce/sonra"** olarak kapatıldı:

- **Şahsi ve küçük işler (≈30–500 video, ev/residential IP):**
  `yt-dlp` / `youtube-transcript-api` direct adapter'ları, bounded ardışık
  çekim + backoff. Araç maliyeti sıfır; bakım `pip install -U` + adapter
  testleri. Block'un asıl tetiği araç değil IP türüdür: datacenter IP'leri
  sert bloklanır, ev IP'si ölçülü ardışık yüke çok daha toleranslıdır
  (Faz 0B spike bunu ölçer).
- **Büyük/müşteri işleri (binlerce video, sunucudan, teslim tarihi var):**
  operasyon dışarı alınır — iki eşdeğer yol:
  (a) **hosted transcript API** `TranscriptProvider` protokolüne adapter
  olarak takılır (§2 tablosundaki "Hosted transcript API" satırı);
  (b) direct adapter'lar **ücretli residential proxy / IP rotation servisi**
  arkasında çalıştırılır. Satın alınan şey ucuzluk değil öngörülebilirliktir:
  ban riski ve anti-block bakımı vendor'a devredilir.
- **Sıfırdan custom scraper yazılmaz.** `yt-dlp` zaten topluluk bakımlı
  custom scraper'dır (Innertube değişikliklerine günler içinde yama); aynı
  yarışı tek başına koşmak her senaryoda zaman-para kaybıdır. Kendi
  `captionTracks` adapter'ımız yalnız §3'teki dar koşullarda gündeme gelir.

Fiyat taraması (2026-07 doğrulandı; sürümler değişir, sipariş öncesi tekrar
bakılır):

| Sağlayıcı | Giriş planı | ~1.000 video maliyeti |
|---|---|---|
| TranscriptAPI | $5/ay (1K kredi) | ~$1.5–2.5 |
| Supadata | $17/ay (3K), $47/ay (30K) | ~$1.6–5.7 |
| youtube-transcript.io | $9/ay | düşük; hafif özellik seti |
| SearchAPI | $40/ay (~5K arama) | ~$8 — bu iş için pahalı |

Maliyet gerçeği: tipik müşteri işinde (500–2.000 videoluk kanal) transcript
edinme $1–12 iken aynı işin LLM özetleme maliyeti $30–150 aralığındadır;
transcript katmanı toplam maliyetin **%1–5'idir**. Bütçe planında darboğaz
LLM tarafındadır, edinme tarafı değil.

Riskler: hosted transcript API'ler de aynı gri-alan scraping'ini yapar ve
kapanabilir — adapter zinciri bu yüzden tek vendor'a bağlanmaz; scrape
edilmiş verinin müşteriye tesliminin hukuki tarafı araçtan bağımsız olarak iş
sözleşmesinde ele alınır.

## 7. Ölçek planı

### 100 video

```text
single sync -> single transcript worker -> single enrichment worker
```

- Concurrency 1.
- Local/home IP.
- Cache ve idempotency.
- Hosted API yok.

### 1.000 video

```text
manifest -> Postgres jobs -> bounded worker pool -> provider budgets
```

- Önce concurrency 1 baseline; sonra 2 ve en fazla ölçülmüş 3.
- Provider bazlı circuit breaker.
- Retryable ve terminal hata ayrımı.
- Başarısız videolar için browser/manual recovery listesi.
- LLM kuyruğu transcript kuyruğundan bağımsız.

### 10.000 video

```text
batch batches
   |
   +--> direct-provider budget
   +--> hosted-provider budget (optional)
   +--> manual/ASR exception queue
   |
checkpoint + metrics + resumable execution
```

- 10.000 video aynı anda çağrılmaz.
- Kaynak playlist/channel ve provider bazında batch partition yapılır.
- Her batch durdurulabilir, yeniden başlatılabilir ve aynı sonucu üretir.
- Başarı oranı düşerse circuit breaker batch'i durdurur; yeni IP/proxy ile
  otomatik saldırgan retry yapılmaz.
- Hosted provider kullanılsa bile transcript hash/provenance ortak modelde
  saklanır; vendor değişimi enrichment'i bozmaz.
- ASR ayrı maliyet/izin kapısından geçer.

## 8. Seçim algoritması

Provider sırası hard-code edilmez:

```text
policy = language + source + scale_tier + last_provider_health

cache hit                         -> return
owned video + official available -> official
direct provider primary          -> try
classified fallback condition    -> direct provider secondary
interactive recovery allowed     -> browser/manual request
explicit ASR opt-in               -> ASR
otherwise                         -> needs_transcript
```

Provider sağlığı 5-10 son istekle değil, bounded pencere ve minimum örnek
sayısıyla değerlendirilir. Kişisel kullanımda ani otomatik provider flip yerine
operator-visible öneri tercih edilir.
