# Hosted API ve 10.000 Video Seçenekleri

Hosted provider değerlendirmesi doğrudan adapter'ların başarısız olduğu veya
operasyon maliyetinin kişisel olarak anlamsızlaştığı ölçek içindir. MCP ile
REST ayrımı erişim kapasitesi değildir; MCP yalnız aynı servisi agent'a açan
başka bir kontrattır.

## İncelenen seçenekler

### Supadata

Resmi dokümandaki `/youtube/transcript/batch` endpoint'i:

- video ID listesi, playlist ID veya channel ID kabul ediyor;
- async `jobId` döndürüyor;
- playlist/channel için tek batchte `1-5000` limit belgeliyor;
- dil ve plain-text seçeneği sunuyor.

Kaynak: https://docs.supadata.ai/api-reference/endpoint/youtube/transcript-batch

10.000 video için iki veya daha fazla batch job doğal biçimde uyuyor. Ancak
fiyat, retention, başarısız video davranışı, timestamp/manual-auto provenance
ve export sözleşmesi canlı trial ile doğrulanmadan seçilmemeli.

### TranscriptAPI.com

Resmi API dokümanı:

- transcript endpoint'inde timestamp segmentleri ve language priority;
- ücretsiz metadata/language info endpoint'i;
- playlist/channel pagination;
- 200 request/dakika/key rate limit ve `Retry-After` header'ı;
- yalnız başarılı transcript cevabında credit iddiası;
- REST ve hosted MCP yüzeyi

belgeliyor.

Kaynaklar:

- https://transcriptapi.com/docs/api/
- https://transcriptapi.com/swagger

Bu özellikler 1.000-10.000 aralığında kontrollü client-side batch için uygun.
Vendor'ın hız/başarı pazarlama iddiaları bağımsız kanıt sayılmaz; aynı 30 video
fixture'ında direct adapter'larla karşılaştırılmalıdır.

### SerpAPI YouTube Video Transcript

Video başına `youtube_video_transcript` engine'i; language, ASR type, chapters
ve timestamp snippet'leri sunuyor. Aynı parametreli 1 saatlik cache sonucunun
ücretsiz olduğu dokümante edilmiş. Native batch endpoint'i görünmediği için
10.000 videoda client-side queue gerekir.

Kaynak: https://serpapi.com/youtube-video-transcript

SerpAPI genel scraping operasyonu güçlü bir vendor olsa da sırf transcript için
batch-native seçeneklere göre daha fazla orchestration gerektirir.

### Apify

Tek bir kanonik transcript API yerine farklı actor'lar ve request queue/run
altyapısı vardır. Actor seçimi; sahip, sürüm, dataset şeması, proxy maliyeti ve
başarı oranını ayrı ayrı değerlendirir. `steipete/summarize` Apify'ı en son
fallback olarak kullanıyor; bu, bizim de ilk tercih yapmamız için yeterli kanıt
değildir.

## Hosted provider adapter kontratı

Hosted sonuç da local sonuçla aynı canonical modele dönüşmelidir:

```text
provider + provider_version
video_id
language + is_generated
segments(start_ms, duration_ms, text)
transcript_hash
attempt/job_id
status/error_class/retry_after
cost_units (varsa)
retrieved_at
```

Vendor payload'ı doğrudan `transcripts` tablosunun kalıcı şeması olmaz.

## 10.000 video için üç gerçek rota

### Rota A — Tamamen self-hosted direct

```text
Postgres jobs -> 1-3 bounded workers -> YTA / yt-dlp -> cache
```

Artı: düşük nakit maliyeti, veri kontrolü.
Eksi: günler sürebilir; block/PO-token başarısı belirsiz; operatör zamanı.

Kullanım: Kişisel backlog zaman baskısı olmadan işlenecekse ilk deneme.

### Rota B — Hibrit

```text
direct adapters
    -> yalnız retryable/blocked subset
    -> hosted batch provider
    -> browser/manual exception
```

Artı: direct başarıların maliyeti yok; zor subset vendor'a gider.
Eksi: iki operasyon yüzeyi ve sonuç eşdeğerliği testi gerekir.

Kullanım: Önerilen 1.000-10.000 yaklaşımı.

### Rota C — Hosted-first migration

```text
manifest -> hosted async batch -> canonical import -> enrichment
```

Artı: en hızlı başlangıç ve daha öngörülebilir throughput.
Eksi: maliyet/vendor bağımlılığı, retention ve kullanım politikası.

Kullanım: Tek seferde büyük arşiv importu için, trial sonucu yeterliyse.

## Benchmark olmadan karar verilmeyecek alanlar

- 30 ortak videoda retrieval başarı oranı;
- manual/auto ve dil doğruluğu;
- timestamp bütünlüğü;
- 100 videoluk küçük batch duvar süresi;
- retry/429/5xx davranışı;
- aynı video için hash eşdeğerliği;
- başarısız isteğin ücreti;
- API'nin raw transcripti ne kadar tuttuğu;
- export/hesap kapanışı sonrası veri erişimi.

## Hüküm

10.000 video hedefi dış provider'ı zorunlu yapmıyor; fakat hibrit adapter için
şimdiden yer ayırmayı mantıklı kılıyor. İlk hosted spike adayı batch-native
Supadata ile ayrıntılı rate-limit dokümanı olan TranscriptAPI'dir. Bu bir satın
alma kararı değil, benchmark kısa listesidir.
