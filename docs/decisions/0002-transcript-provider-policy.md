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

## Ara bulgu — provider sırası (2026-07-16, ölçüldü)

Öneri maddesi 2 ("primary/fallback sırası sonuç görülmeden sabitlenmez") artık
kısmen kapanabilir. Tek videoluk kontrollü ölçüm:

| Provider | Süre | İstek/video | Ne yapıyor |
|---|---:|---:|---|
| `youtube-transcript-api` | 1.59 s | ~2 | doğrudan timedtext endpoint |
| `yt-dlp` (o günkü harness hali) | 2.6 s | ~4+ | 2 subprocess × tam player extraction |

Karar: **`youtube-transcript-api` primary, `yt-dlp` fallback.** Belirleyici
sebep hız değil **ban yüzeyi**: yt-dlp aynı veriyi ~2 katı istekle alıyordu,
çünkü altyazı için gereğinden fazlasını (tam player yanıtı, format listesi)
çekiyor. Her video için ikisini birden çağırmak trafiği gereksiz ikiye
katlıyordu; kullanıcının standing decision'ı da bunu yasaklıyor. Faz 0B
benchmark'ı karşılaştırma amacıyla ikisini bağımsız çağırabilir — bu üretim
ritmi değildir.

Ek olarak yt-dlp adapter'ı için sabitlenen extractor ayarları:
`youtube:client=tv` ve `youtube:skip=translated_subs`. `client=tv` ölçüldü ve
varsayılan client ile **birebir aynı** çıktıyı verdi (aynı event sayısı, aynı
karakter sayısı, aynı timestamp'ler); ban kırıcı değil, ucuz sertleştirmedir.
Gerekçe ve blok teşhisi için bkz. `docs/transcript-acquisition.md`.

## Spike sonucu — 30 video, tam koşu (2026-07-16)

Donmuş eşiklerin **üçü de geçti**; koşu eksiksiz (60/60 job adapter'a ulaştı,
deferred yok, circuit açılmadı, medya dosyası oluşmadı):

| Provider | Bulunan | Başarı | Medyan | p95 |
|---|---:|---:|---:|---:|
| `youtube_transcript_api` | 30/30 | %100 | 1.63 s | 8.91 s |
| `yt_dlp` | 30/30 | %100 | 8.82 s | 10.92 s |

- Combined retrieval ≥90% → **%100, geçti**
- Bir primary aday ≥80% → **geçti**
- p95 <20 s → **geçti**
- Timestamp bütünlüğü: ters timestamp yok; truncation guard 0 şüpheli, minimum
  kapsama %99.8 (yani transkriptler video süresinin tamamını kaplıyor).

yt-dlp'nin medyanının yüksekliği ağırlıklı olarak kendi `--sleep-subtitles 5`
değerinden gelir, ağ yavaşlığından değil; yine de API ~5 kat hızlı ve yarı
istek yüzeyiyle çalışıyor. Primary/fallback sırası bu sonuçla doğrulandı.

Rapor: `research/2026-07-16-transcript-spike-results.md` (identifier-free).

Kalan kapı **teknik değil politik**: A/B/C erişim politikası kullanıcının açık
tercihidir. Ölçüm yalnız "unofficial adapter'lar bu fixture'da çalışıyor mu"
sorusunu yanıtlar; "kullanmalı mıyız" sorusunu yanıtlamaz. Kullanıcı A, B veya
C'yi seçtiğinde bu ADR `Accepted` olur.
