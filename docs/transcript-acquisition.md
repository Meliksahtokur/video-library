# Transcript Edinme Politikası

Durum: **Karar bekliyor**. Uygulama öncesi spike zorunludur.

## 1. Neden en riskli katman?

Playlist metadata'sını almak görece kararlı ve ucuzdur. Üçüncü taraf videoların
altyazısını otomatik edinmek ise video sahipliği, subtitle türü, dil, rate
limit, IP/cookie davranışı ve upstream değişikliklerinden etkilenir. Bu yüzden
LLM mimarisinden önce provider başarısı ölçülmelidir.

## 2. Önerilen adapter zinciri

1. **Cache/import:** Daha önce aynı transcript hash'i alınmışsa dış çağrı yok.
2. **Official captions adapter:** Yetki ve sahiplik kapsamına uyan videolarda
   resmi yol. Üçüncü taraf genel videolar için çalışacağı varsayılmaz.
3. **Direct adapter A/B:** `youtube-transcript-api` ile subtitle-only `yt-dlp`
   adayları spike'ta aynı koşullarda ölçülür; sıra önceden sabitlenmez.
4. **Browser/manual import:** Token-gated veya private kullanıcı akışında
   kullanıcı tetikli transcript-panel capture/import.
5. **Hosted transcript adapter:** Yalnız 1.000-10.000 video ölçeğinde ölçülmüş
   operasyon ihtiyacı varsa opsiyonel. Ölçek eşiği kararı (2026-07-16): şahsi/
   küçük işler direct adapter'larla, büyük/müşteri işleri hosted API veya
   ücretli residential proxy ile —
   bkz. [acquisition-and-scale-strategy.md §6b](acquisition-and-scale-strategy.md).
6. **Opt-in ASR:** Altyazı yoksa `needs_transcript`. Ses indirip
   Whisper benzeri ASR çalıştırmak maliyet ve hukuki/operasyonel risk nedeniyle
   otomatik varsayılan değildir.

Bir provider'ın "bulamadı" sonucu ile geçici ağ/rate-limit/parse hatası aynı
sayılmaz. Zincir yalnız sınıflandırılmış sonuçlara göre ilerler.

## 3. Provider protokolü

```python
class TranscriptProvider(Protocol):
    async def fetch(
        self,
        video_id: str,
        preferred_languages: list[str],
    ) -> TranscriptResult: ...
```

`TranscriptResult` en az şunları taşır:

- `status`: `found | not_found | retryable_error | terminal_error`
- `provider`
- `language` ve mümkünse source language
- `is_generated`
- `segments[]`: `start_ms`, `duration_ms`, `text`
- `retrieved_at`
- `provider_metadata` (redacted ve boyut sınırlı)
- normalize metinden `transcript_hash`

Adapter exception'ları dışarı sızdırmak yerine ortak hata taksonomisine çevrilir:
`rate_limited`, `blocked`, `auth_required`, `not_available`, `parse_changed`,
`network`, `unknown`.

## 4. Güvenli varsayılanlar

- Cookie/proxy kullanımı MVP varsayılanı değildir.
- Kullanıcı hesabı cookie'si merkezi servise sessizce bağlanmaz.
- Browser companion cookie veya credential göndermez; yalnız ID/segment yollar.
- Video/audio indirme yalnız açık opt-in ile yapılır.
- Ham provider cevabı sınırsız loglanmaz.
- Exponential backoff + jitter ve provider bazlı circuit-breaker uygulanır.
- Aynı videoya paralel provider çağrısı yapılmaz; job lease'i tek sahip yaratır.
- Kullanım koşulları ve erişim politikası kararı deploy öncesi kayda geçirilir.

## 5. 30 videoluk spike

Temsilî küme bilinçli seçilir:

- manual ve auto transcript;
- Türkçe, İngilizce ve çok dilli;
- transcript kapalı/yok;
- kısa, uzun ve canlı yayın kaydı;
- farklı yaş ve popülerlik;
- mümkünse sahip olunan ve üçüncü taraf videolar.

Her videoda `youtube-transcript-api` ve subtitle-only `yt-dlp` bağımsız denenir.
Problemli küçük alt kümede browser capture ayrıca ölçülür. Ölçümler:

- başarı ve doğru `not_found` oranı;
- dil/manual-auto doğruluğu;
- segment/timestamp bütünlüğü;
- median/p95 süre;
- retry sonrası başarı;
- istek sayısı ve rate-limit/block belirtileri;
- normalize metin eşdeğerliği;
- upstream hata sınıfı.

### Geçiş kriteri

Unofficial yol ancak şu koşullarla MVP'ye girer:

- örnek kümede kabul edilen başarı eşiği belgelenmiş;
- `not_found` ile geçici hata ayrılabiliyor;
- rate-limit davranışı bounded retry ile yönetilebilir;
- video indirmeden timestamp'li transcript alınabiliyor;
- kullanım riski kullanıcı tarafından açıkça kabul edilmiş.

Sayısal eşikler spike başlamadan `research/transcript-spike-plan.md` içinde
dondurulmalıdır; sonuç görüldükten sonra hedef değiştirilmez.

## 6. Karar seçenekleri

- **A — Unofficial kabul:** iki direct adapter ölçülen sırayla; browser recovery
  ve ASR opt-in.
- **B — Official/manual only:** sahip olunan videolar ve manuel transcript
  importu; üçüncü taraf otomasyon yok.
- **C — Hibrit allowlist:** yalnız açıkça seçilmiş playlist/video kaynaklarında
  unofficial adapter.

Varsayılan öneri spike sonuçlarına bağlı **C**, kullanım tatmin ediciyse **A**'ya
genişletmektir.

Detaylı seçenek ve 100/1.000/10.000 ölçek politikası için
[acquisition-and-scale-strategy.md](acquisition-and-scale-strategy.md) esas
alınır.
