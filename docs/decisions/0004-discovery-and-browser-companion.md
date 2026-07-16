# ADR-0004: Playlist discovery ve browser companion

- Durum: Proposed
- Tarih: 2026-07-16

## Bağlam

Resmi API public/custom playlist metadata'sı için düşük maliyetli ve kararlıdır,
fakat private kullanıcı verisi OAuth gerektirir; `Watch Later` öğeleri API'den
alınamaz. Transcript endpoint'i de üçüncü taraf genel kullanımını çözmez.

## Öneri

1. Public/custom playlist discovery için YouTube Data API adapter'ı.
2. API key istemeyen fallback olarak `yt-dlp --flat-playlist`.
3. Watch Later/private/ad-hoc içerik için loopback servise bağlı küçük browser
   companion.
4. Browser companion mümkünse transcript panelinden timestamp segmentlerini de
   import eder.

## Sonuçlar

- Resmi API transcript için yanlış kullanılmaz.
- Watch Later'a bağımlı ürün vaadi verilmez.
- Kişisel kullanım akıcı kalır.
- Headless browser production ana yolu olmaz.
- Extension ayrı güvenlik, sürüm ve UI bakım yüzeyi getirir.
