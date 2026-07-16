# Transcript Provider Spike Planı

- Durum: Proposed; örnek video ID'leri ve eşikler sonuç alınmadan önce review
  edilip dondurulacak.
- Süre hedefi: 1-2 çalışma günü
- Kod hedefi: production adapter değil, tekrar çalıştırılabilir ölçüm harness'i

## 1. Cevaplanacak sorular

1. Üçüncü taraf videolarda manual ve auto transcript hangi başarıyla alınır?
2. `youtube-transcript-api` ile subtitle-only `yt-dlp` aynı videolarda nasıl
   farklı davranır?
3. `not_found`, geçici block/rate-limit ve upstream parse değişikliği güvenilir
   biçimde ayrılabilir mi?
4. Dil, generated/manual ve segment timestamp metadata'sı korunur mu?
5. Cookie, proxy veya video/audio indirmeden kişisel kütüphane ölçeği
   sürdürülebilir mi?

## 2. Örneklem

30 sabit video ID'si `research/fixtures/transcript-sample-v1.json` içinde
saklanacak. Video içeriği veya transcript repoya kopyalanmayacak.

Örneklem şu özellikleri kapsar; bazı özellikler aynı videoda kesişebilir:

| Özellik | Asgari sayı |
|---|---:|
| UI'da manual caption görülen | 8 |
| UI'da auto caption görülen | 8 |
| Birden çok dil/translation track | 4 |
| Türkçe ana dil | 8 |
| İngilizce ana dil | 8 |
| Caption kapalı veya bulunmayan | 4 |
| 60 dakikadan uzun | 4 |
| 5 dakikadan kısa | 3 |
| Canlı yayın kaydı/premiere | 2 |
| Kullanıcının sahip olduğu, izinli test videosu | mümkünse 2 |

Her fixture beklenen sonucu kesin hakikat olarak değil, test öncesi manuel UI
gözlemi olarak taşır: `expected_caption_presence`, `expected_languages`,
`expected_generation_kind`, `observed_at`.

## 3. Deney koşulları

- Aynı makine ve bağlantı.
- Cookie yok, proxy yok, oturum açmış kullanıcı hesabı yok.
- Video/audio download kapalı.
- Her provider her videoda bağımsız denenir; biri başarılı oldu diye diğeri
  atlanmaz.
- Provider başına en fazla iki retry; exponential backoff + jitter.
- The engine waits exactly six seconds between provider calls. `yt-dlp` adds
  internal extraction/subtitle sleeps but performs zero retries. A 429/block
  opens that provider's circuit while healthy jobs for another provider
  continue; the engine retries the deferred job after cooldown and records the
  cooldown event.
- Provider sürümü, Python sürümü, tarih, IP ortam türü (local/cloud; IP'nin
  kendisi değil) ve komut/config hash'i kaydedilir.

## 4. Kaydedilecek sonuç

Her `(run_id, video_id, provider)` satırı:

- `status`: `found | not_found | retryable_error | terminal_error`;
- normalize `error_class` ve redacted kısa hata;
- süre ve attempt sayısı;
- dil, manual/generated ve segment sayısı;
- ilk/son timestamp, boş/ters segment sayısı;
- normalize transcript hash ve karakter sayısı;
- video/audio dosyası yaratılıp yaratılmadığı;
- provider-specific metadata'nın bounded özeti.
- attempted provider listesi ve source metrics;
- video süresine göre olası transcript truncation işareti;
- cache status: `hit | miss | negative_hit | fallback`.

Transcript metni varsayılan sonuç raporuna yazılmaz. Karşılaştırma hash,
segment metrikleri ve en fazla kısa redacted fixture örnekleriyle yapılır.

## 5. Önerilen geçiş eşikleri

Bu eşikler sonuç görülmeden önce onaylanmalıdır:

- UI'da caption olduğu gözlenen videolarda iki unofficial provider'ın birleşik
  retrieval oranı en az `%90`.
- Seçilecek primary provider tek başına en az `%80` retrieval oranı.
- Caption bulunmayan kontrol grubunda yanlış `found` sonucu `0`.
- Bulunan transcriptlerde timestamp'ler monoton ve segmentlerin en az `%99`u
  boş olmayan metin taşır.
- Soğuk koşuda p95 video süresi `20 saniye` altında.
- İki retry sonrasında sınıflandırılamayan/geçici hata tüm denemelerin `%10`unu
  aşmaz.
- Hiçbir testte video/audio medya dosyası oluşmaz.

Ek contract vakaları:

- manual/auto aynı dilde track ranking;
- rolling VTT overlap dedup;
- `exp=xpe`/PO-token hata sınıfı;
- SPA/browser page identity değişimi;
- positive/negative cache TTL;
- problemli en az 5 videoda browser panel capture ile direct adapter
  hash/segment karşılaştırması.

Eşik kaçırılırsa sonuç "biraz daha retry/proxy ekle" diye otomatik
iyileştirilmez; kapsam official/manual-only veya allowlistli hibrite daraltılır.

## 6. Provider seçme skoru

Primary seçim sırası önceden sabitlenmez. Karar ağırlıkları:

- retrieval doğruluğu ve hata ayrımı: `%40`;
- timestamp/dil/provenance kalitesi: `%25`;
- latency ve retry davranışı: `%15`;
- bakım yüzeyi/dependency ağırlığı: `%10`;
- playlist metadata akışıyla entegrasyon kolaylığı: `%10`.

Bir provider primary, diğeri yalnız farklı hata sınıflarında fallback olabilir.
Aynı videoda körlemesine iki provider çağrısı production davranışı değildir.

## 7. Çıktılar

- tekrar çalıştırılabilir spike CLI;
- fake/fixture testleri ve sınıflandırılmış error mapping;
- ham metin içermeyen CSV/JSON ölçüm sonucu;
- provider karşılaştırma raporu;
- ADR-0002 için A/B/C karar önerisi;
- seçilen adapter kontratı ve production retry bütçesi.

## 8. Spike dışı

- proxy ve cookie çözümü;
- audio download/Whisper benchmark;
- LLM özet kalitesi;
- vector search;
- sürekli scheduler veya UI.
