# TubeArchivist

- URL: https://github.com/tubearchivist/tubearchivist
- İnceleme tarihi: 2026-07-16
- İncelenen sürüm: `master`/`develop`; ~2.666 commit, ~8.3k yıldız
- Lisans: **GPL-3.0** (`LICENSE` dosyası raw fetch ile doğrulandı)
- Stack: Django backend + ayrı frontend, **Elasticsearch + Redis zorunlu**,
  Docker-only kurulum, 2-4 GB RAM önerisi; yt-dlp ile video indirme;
  Jellyfin/Plex plugin'leri, Firefox/Chrome companion extension

> **Yöntem farkı:** Kaynak kod klonu + GitNexus yapılmadı; README/resmi docs
> temelli ürün-ölçeği ön incelemedir.

## Ne yapıyor

Self-hosted YouTube medya sunucusu: kanallara abone olur, videoları yt-dlp
ile **indirir**, metadata'yı Elasticsearch'te indeksler, web arayüzünde
offline oynatır, izlendi/izlenmedi takibi yapar. Zamanlanmış otomatik
tarama/indirme scheduler'ı vardır.

## Bizim spec ile örtüşme

Örtüşen tek katman "kaynağa abone ol → yeni içeriği fark et → indeksle →
ara". Bu katmanı büyük ölçekte, yıllardır, yt-dlp üzerinde çalıştırıyor
olması bizim discovery/sync tasarımımız için değerli bir yaşayan kanıt.
Gerisi zıt yönde:

- Ürünün amacı **medya arşivi** (video dosyasının kendisi); bizimki
  transcript'ten türetilmiş bilgi. "Transcript-first, indirme yok" ilkemizin
  tam tersi.
- LLM özet/sınıflandırma yok; arama metadata/başlık düzeyinde.
- Elasticsearch + Redis + sürekli çalışan Docker stack'i, ADR-0003'ün
  bilinçli olarak reddettiği ağırlıkta bir runtime.

## Güçlü yanlar

- Abonelik + scheduler + yt-dlp kombinasyonunun kanıtlanmış, 8k+ yıldızlı
  operasyonu; rate-limit/block gerçekliğiyle yıllardır yaşıyor.
- Companion browser extension'ı olan bir diğer olgun örnek (SubtideX ve
  tldw'ye ek üçüncü referans).
- İzlendi/izlenmedi durumu gibi kütüphane-yaşam-döngüsü fikirleri.

## Bizim için alınacaklar

- Scheduler/abonelik davranış desenleri yalnız ürün düzeyinde: incremental
  kanal tarama sıklığı, kullanıcıya görünür kuyruk/indirme durumu.
- Companion extension'ın kapsam sınırı ("sayfadan servise gönder") örneği.

## Alınmaması gerekenler

- GPL kod kopyası.
- ES + Redis + daemon mimarisi (ADR-0003 ihlali).
- Download-first model.

## Doğrudan kullanılabilir mi?

Farklı problem: video dosyalarını arşivlemek isteyen kullanıcı için evet,
bizim bilgi-kütüphanesi hedefimiz için hayır. Yan yana kullanım bile anlamlı
olabilir (arşiv TubeArchivist'te, bilgi bizde) fakat bağımlılık kurulmaz.

## Hüküm

Komşu problemin en olgun çözümü ve "subscription-watch yt-dlp ile yıllarca
sürdürülebiliyor" tezinin kanıtı. Mimari olarak anti-örnek: bizim hafif
runtime kararımızın neden doğru olduğunu gösteren referans.
