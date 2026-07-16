# Karakeep (eski adıyla Hoarder)

- URL: https://github.com/karakeep-app/karakeep — https://karakeep.app
- İnceleme tarihi: 2026-07-16
- İncelenen sürüm: docs `v0.32.0`; "under heavy development" uyarısı aktif
- Lisans: **AGPL-3.0** (`LICENSE` dosyası raw fetch ile doğrulandı)
- Stack: TypeScript/Next.js, self-hosted; Chrome/Firefox/Safari extension,
  iOS/Android uygulamaları, REST API, Ollama dahil LLM desteği

> **Yöntem farkı:** Kaynak kod klonu + GitNexus yapılmadı; resmi dokümantasyon
> temelli ürün-ölçeği ön incelemedir.

## Ne yapıyor

"Bookmark everything" uygulaması: link, not, görsel, PDF kaydeder;
**LLM ile otomatik tag ve özet** üretir (local Ollama destekli). Liste,
tam metin arama, OCR, RSS auto-hoarding, rule-based yönetim motoru,
tam sayfa arşivleme (monolith) ve **yt-dlp ile otomatik video arşivleme**
içerir. Browser extension + mobil uygulamalarla intake çok akıcı.

## Bizim spec ile örtüşme

Yüzeysel bakışta "YouTube linkini at → AI etiketlesin → sonra ara" akışını
veriyor. Fakat derinlemesine bakınca farklı bir problem çözüyor:

- Transcript-first pipeline yok; video "içeriği" transcript segmentleri
  değil, sayfa metni/arşiv düzeyinde ele alınır.
- Timestamp evidence ve videoda ana dönüş (FR-009) yok.
- Tag'ler serbest LLM çıktısıdır; kontrollü eksen/allowlist/proposal
  governance (FR-006/007) yok.
- Playlist sync kavramı yok (RSS var, YouTube playlist izleme birincil
  senaryo değil).
- Video arşivleme yt-dlp ile **medya indirir** — bizim ilkemizin tersi.

## Güçlü yanlar

- Intake UX olgunluğu: extension + mobil + RSS + REST API + rule engine.
  Bizim browser companion tasarımı için iyi ürün referansı.
- Local-LLM (Ollama) ile otomatik etiketlemenin çalışan, popüler örneği.
- Self-hosting first; aktif topluluk.

## Bizim için alınacaklar

- Companion/intake UX desenleri (yalnız ürün davranışı düzeyinde).
- Rule-based engine fikri: ileride "şu playlistten gelenlere şu amaç etiketi"
  gibi deterministik kurallar için ilham.
- "AI tag'i insan onayıyla düzeltme" akışı, taxonomy proposal review UX'ine
  ilham verebilir.

## Alınmaması gerekenler

- AGPL kod kopyası (kategorik hayır; `youtube-transcriber` ile aynı politika).
- Serbest LLM tag üretimi; bizde allowlist + proposal var.
- Medya indiren video arşivleme varsayılanı.

## Doğrudan kullanılabilir mi?

Kullanıcının ihtiyacı "linki kaydet, AI etiketlesin, sonra bul" seviyesine
inerse evet — o senaryoda bizim projeye gerek kalmaz. Fakat spec'imizin
çekirdek gereksinimleri (timestamp'li transcript kanıtı, kontrollü taksonomi,
playlist sync, provenance) Karakeep'te yok ve ürün felsefesi gereği
eklenmesi de beklenmez.

## Hüküm

Rakip değil komşu ürün: "bookmark + AI tag" problemini çözüyor, bizim
"transcript'e dayalı bilgi kütüphanesi" problemimizi değil. Kod reuse yok
(AGPL); intake/governance UX'i için ilham kaynağı.
