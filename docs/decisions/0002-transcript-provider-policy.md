# ADR-0002: Üçüncü taraf transcript politikası

- Durum: Proposed
- Tarih: 2026-07-16

## Bağlam

Resmi captions yolu her üçüncü taraf video için genel transcript indirme API'si
olarak kabul edilemez. Unofficial kütüphaneler daha geniş erişim sağlayabilir,
fakat upstream değişikliği, block/rate-limit ve kullanım politikası riski taşır.

## Öneri

Kararı 30 videoluk spike sonrasına bırak. Teknik varsayım:

1. `youtube-transcript-api` ve subtitle-only `yt-dlp` eşit koşullarda ölçülür;
2. primary/fallback sırası sonuç görülmeden sabitlenmez;
3. browser companion problemli videolar için kullanıcı tetikli recovery'dir;
4. hosted transcript API yalnız ölçülmüş ölçek ihtiyacında adapter olarak girer;
5. ASR yalnız açık opt-in;
6. provider zinciri allowlist ile dar başlar.

## Karar kapısı

Kullanıcı aşağıdakilerden birini açıkça kabul etmelidir:

- A: unofficial genel kullanım;
- B: official/manual only;
- C: playlist/video allowlistli hibrit kullanım.

Spike sonucu, kabul ölçümleri ve risk tercihi bu ADR'yi `Accepted` veya
`Rejected` durumuna taşıyacaktır.
