# SubtideX

- URL: https://github.com/yniijia/SubtideX
- Branch/HEAD: `main` / `8738fa47fdc742477e3d59766b222509062e49ca`
- İncelenen commit tarihi: 2026-06-29
- Lisans: MIT (`LICENSE` mevcut)
- Stack: saf Manifest V3 JavaScript extension
- GitNexus: 301 node, 838 edge, 22 cluster, 25 flow
- Test/CI: otomatik test ve workflow bulunamadı

## Gerçek extraction flow

```text
getYouTubeSubtitles
    -> transcript panel open + DOM capture
    -> MAIN-world InnerTube/get_transcript capture
    -> player captionTracks (PO-token değilse)
    -> video textTracks
    -> kullanıcıya paneli aç/refresh et recovery mesajı
```

Kaynak kanıtı:

- `content.js::getYouTubeSubtitles`
- `content.js::extractFromTranscriptPanel`
- `content.js::extractFromPlayerData`
- `innertube-extract.js::extractSubtitlesViaInnertube`
- `innertube-extract.js::captureTranscriptViaPanel`
- `background.js::handleInnertubeExtraction`

## Güçlü yanlar

- PO-token gerektiren `exp=xpe` caption URL'lerini tanıyor ve kör fetch etmiyor.
- Transcript panelini otomatik açıp virtualized container'ı scroll ediyor.
- Shadow/deep DOM, eski renderer ve yeni view-model varyantlarını deniyor.
- MAIN-world injection ile extension isolated-world sınırını doğru geçiyor.
- SPA/reload sonrası content scripti tekrar inject edip ping ediyor.
- Yalnız `activeTab`, `scripting`, `downloads`, `storage` ve YouTube host izni.
- Dependency/build sistemi olmadan küçük dağıtım.

## Zayıf yanlar

- `content.js` ve `innertube-extract.js` çok büyük, çok sayıda fallback tek
  dosyada iç içe.
- Otomatik test yok; YouTube DOM drift'inde regression riski yüksek.
- Çıktı CSV download odaklı; güvenli loopback import ve pairing yok.
- Bazı brute-force DOM stratejileri bakım maliyetli.

## Doğrudan kullanma seçeneği

SubtideX'i olduğu gibi dependency yapmak yerine iki seçenek var:

1. MIT attribution ile dar bir fork: export yerine localhost ingest eklemek;
2. Aynı stratejileri temiz modüller ve test fixture'larıyla yeniden uygulamak.

Portföy kalitesi için ikinci seçenek daha iyi; seçici parser/selector kodu reuse
edilecekse copyright ve MIT notice korunmalıdır.

## Bizim browser companion kapsamı

- `Add to Library`: video ID/URL gönder.
- `Capture Transcript`: panel/track segmentlerini canonical JSON olarak gönder.
- Page identity/video ID doğrulaması.
- Pairing token + Origin allowlist.
- Cookie/API key gönderme yok.
- DOM fixture ve extension E2E testleri.

## Hüküm

Browser companion için en yararlı MIT referansı. Mimari sadeleştirilerek ve test
yüzeyi eklenerek uyarlanmalı.
