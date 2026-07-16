# yt-fts (YouTube Full Text Search)

- URL: https://github.com/NotJoeMartinez/yt-fts
- İnceleme tarihi: 2026-07-16
- İncelenen sürüm: `main`; ~425 commit, ~1.8k yıldız
- Durum: **Terk edilmiş** — README açıkça "This project is abandoned" diyor
- Lisans: **Unlicense / public domain** (`LICENSE` dosyası raw fetch ile doğrulandı)
- Stack: Python (pip package), yt-dlp ile subtitle scrape, SQLite + FTS
  (Enhanced Query Syntax), semantic search (OpenAI/Gemini embeddings + chromadb),
  LLM/RAG chat, özet komutu

> **Yöntem farkı:** Kaynak kod klonu + GitNexus yapılmadı; README/PyPI temelli
> ön incelemedir. Reuse öncesi ilgili modüller kaynak kodda doğrulanmalıdır.

## Ne yapıyor

Bir kanalın veya playlistin tüm altyazılarını yt-dlp ile indirir, SQLite'a
yükler ve komut satırından tam metin arama sunar. Arama sonucu **timestamp'li
YouTube URL'si** üretir — bizim FR-009'un (kaynağa dönüş) birebir kanıtlanmış
hali. Üzerine embeddings ile semantic search, RAG chat ve video özeti eklemiş.

## Bizim için önemli komut yüzeyi

- `download --playlist --jobs N --cookies-from-browser` — paralel subtitle
  indirme (varsayılan 8 job; bizim spike'ımız concurrency 1-2 ile başlıyor,
  bu fark block davranışı karşılaştırması için değerli).
- `diagnose` — 403/block sorunlarını teşhis eden ayrı komut. Bu komutun
  **var olması**, YouTube'un unofficial erişime uyguladığı baskının ve bizim
  ADR-0002 riskimizin bağımsız kanıtıdır.
- `update` — kanal bazlı incremental yenileme; "sonradan eklenen altyazıyı
  tekrar dene" davranışı bizim `needs_transcript` retry fikrimize benzer.
- `export --format txt|vtt` — transcript export.

## Güçlü yanlar

- FTS + timestamp link UX'i basit ve kanıtlanmış; Faz 5 arama katmanımızın
  en yalın referans implementasyonu.
- Semantic search'ü FTS'in **üzerine opsiyonel** eklemesi, bizim
  "önce full-text, vector ancak ölçülürse" (NFR-009) kararımızla aynı evrim.
- Unlicense: kod parçası almak lisans açısından tamamen serbest
  (attribution yine de kaydedilir).

## Zayıf yanlar

- Terk edilmiş; dependency veya fork adayı değil.
- SQLite + CLI; job/lease, retry sınıflandırması, provenance yok.
- LLM sınıflandırma/taksonomi yok; kütüphane yönetimi kanal-merkezli.
- Cookie kullanımı normalize edilmiş varsayılan gibi sunuluyor; bizim güvenli
  varsayılanlarımıza aykırı.

## Bizim için alınacaklar

- FTS şema/sorgu deseni ve timestamp'li URL üretimi (kod reuse serbest).
- `diagnose` fikri: spike harness'ine küçük bir bağlantı/block teşhis
  alt komutu eklemek operasyonel olarak değerli.
- Block/403 gerçekliğinin belgelenmiş örneği olarak ADR-0002 kanıt setine
  referans.

## Alınmaması gerekenler

- Varsayılan 8 paralel job ile origin'e yüklenmek.
- Cookie'yi olağan çözüm olarak sunmak.
- Kanal-merkezli veri modeli (bizde video kanonik, playlist membership ayrı).

## Doğrudan kullanılabilir mi?

Ürün olarak hayır (terk edilmiş, kapsamı dar). Kod parçası olarak evet —
Unlicense sayesinde FTS/export/diagnose desenleri serbestçe uyarlanabilir.

## Hüküm

Faz 5 (arama) için en iyi yalın referans ve unofficial erişim riskinin
bağımsız kanıtı. Dependency değil, desen ve seçici kod kaynağı.
