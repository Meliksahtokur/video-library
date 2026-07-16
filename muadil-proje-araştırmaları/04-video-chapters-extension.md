# video-chapters-extension

- URL: https://github.com/dpolivaev/video-chapters-extension
- Branch/HEAD: `main` / `73e6d010ff829e97c89ff1c97a53fd771393c3e9`
- İncelenen commit tarihi: 2025-12-18
- Lisans: GPL-3.0 veya sonrası
- Stack: JavaScript browser extension, domain entity/repository katmanları
- GitNexus: 1.274 node, 2.870 edge, 122 cluster, 106 flow
- Yaklaşık test dosyası: 35; 2 CI workflow

## Extraction flow

`src/content/content.js::YouTubeIntegration.scrapeTranscriptFromDom`:

1. Mevcut transcript panelini kontrol eder.
2. Toggle button veya üç-nokta menüsünden paneli açar.
3. `ytd-transcript-segment-renderer` satırlarını bekler.
4. Timestamp + text çıkarır.
5. Paneli kendisi açtıysa kapatır.

## Güçlü yanlar

- SubtideX'e göre çok daha sade, okunabilir DOM flow.
- `VideoTranscript`, `VideoUrl`, `ChapterGeneration` gibi domain nesneleri.
- Watch/Shorts/Live URL normalizasyonu.
- Extension koduna göre anlamlı unit test yüzeyi.
- API key ve provider erişimi infrastructure katmanına ayrılmış.

## Sınırlar

- Yalnız DOM transcript paneline bağlı; captionTracks/Innertube fallback yok.
- Transcript çıktısı erken aşamada düz metne çevriliyor; segment provenance
  zayıflıyor.
- Playlist/batch/storage yok.
- GPL kodunu MIT/Apache gibi permissive lisanslı projeye kopyalamak uygun değil.

## Bizim için alınacaklar

Kod değil şu tasarım fikirleri:

- paneli yalnız gerektiğinde açıp eski UI durumunu geri yüklemek;
- browser integration ile domain modelini ayırmak;
- URL'yi immutable value object olarak normalize etmek;
- selector davranışını DOM fixture testleriyle korumak.

## Hüküm

Browser companion'ın temiz mimari referansı; GPL nedeniyle doğrudan kod reuse
yok. SubtideX'in geniş fallback kapsamı ile bunun modüler yapısı birleştirilmeli.
