# steipete/summarize

- URL: https://github.com/steipete/summarize
- Branch/HEAD: `main` / `be04012c61bf8a20eafc2c86c9318f9b40f3f971`
- İncelenen commit tarihi: 2026-07-16
- Lisans: MIT (`LICENSE` mevcut)
- Stack: TypeScript monorepo, Node >=24, CLI + Chrome extension + optional daemon
- GitNexus: 11.307 node, 29.031 edge, 1.015 cluster, 300 flow sınırı
- Yaklaşık test dosyası: 621; 3 CI workflow

## Gerçek execution flow

```text
resolveTranscriptForLink
    -> transcript cache lookup
    -> YouTube provider
         -> youtubei get_transcript
         -> captionTracks
         -> yt-dlp audio + configured ASR
         -> native YouTube audio + ASR
         -> Apify last resort
    -> diagnostics + attemptedProviders
    -> positive/negative cache write
```

Kaynak kanıtı:

- `packages/core/src/content/transcript/index.ts::resolveTranscriptForLink`
- `packages/core/src/content/transcript/providers/youtube.ts::fetchTranscript`
- `packages/core/src/content/transcript/providers/youtube/provider-flow.ts`
- `packages/core/src/content/transcript/cache.ts`

## Güçlü yanlar

- Provider seçiminden önce cache; başarısızlıkta eski cache fallback'i.
- `attemptedProviders`, source ve notes ile güçlü diagnostics.
- Timestamp/diarization ihtiyacına göre cache uyumluluğu kontrolü.
- YouTubei/captionTracks çıktısının video süresine göre truncated olup
  olmadığını kontrol edip fallback'e geçme.
- Caption parser/provider edge-case'leri için yoğun test yüzeyi.
- Browser extension MAIN-world'de `movie_player`, `ytInitialPlayerResponse` ve
  `captionTracks` okuyabiliyor; panel fallback'i ayrıca mevcut.
- `@steipete/summarize-core/content/youtube-captions` yayınlanan package exportu.

## Doğrudan alınabilecekler

MIT koşulları ve attribution korunarak küçük, dil-bağımsız fikir/fonksiyonlar
incelenebilir:

- caption track ranking ve language preference;
- timestamp normalization;
- truncated transcript kalite kapısı;
- attempted-provider diagnostics şeması;
- positive/negative cache ayrımı;
- browser page identity kontrolü: SPA navigation sonrası eski videonun
  transcriptini yanlış videoya bağlamama.

## Doğrudan dependency olmalı mı?

Varsayılan olarak hayır. Python servis içinde Node 24 monorepo/daemon çalıştırmak
deployment ve debug yüzeyini büyütür. İki olası kullanım vardır:

1. yalnız araştırma oracle'ı: spike'ta üçüncü karşılaştırma sonucu;
2. opsiyonel external adapter: `summarize --extract` subprocess.

İkinci seçenek ancak direct Python adapter'lar belirgin biçimde daha düşük
başarı gösterirse değerlendirilmelidir.

## Alınmaması gerekenler

- Çok sayıda ASR/LLM/web provider'ını V1'e taşımak.
- Caption yoksa otomatik audio download + ASR.
- Firecrawl/URL/PDF/podcast gibi video-library dışı yüzeyler.
- CLI/daemon/extension ürününün tamamını fork etmek.

## Bizim tasarıma etkisi

Provider sonucu yalnız `found/not_found/error` olmamalı; `attempted_providers`,
quality flags, source metrics ve cache status taşımalıdır. Transcript karakter
sayısı ile video süresini karşılaştıran basit truncated-content guard Faz 0
spike'a eklenmelidir.

## Hüküm

En iyi acquisition policy ve test referansı. Ana dependency değil; MIT lisanslı
seçici desen/fonksiyon kaynağı ve davranış oracle'ı.
