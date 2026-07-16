# MVP Yol Haritası

Her faz bir sonraki fazın harcamasını haklı çıkaran kanıt üretir.

## Faz 0A — Muadil proje ve provider araştırması

- En yakın açık kaynak projeleri klonla, lisanslarını kaydet.
- GitNexus + hedefli source inspection ile gerçek execution flow'ları çıkar.
- Kullanılabilir kod, uyarlanabilir desen ve kaçınılacak yaklaşımı ayır.
- Direct, browser, hosted API ve ASR yollarını karşılaştır.

Çıkış kapısı: araştırma matrisi ve proje başına rapor tamamlanmış olmalı.

## Faz 0B — Transcript spike

- 30 temsilî video kümesini dondur.
- `youtube-transcript-api` ve subtitle-only `yt-dlp` adapter prototiplerini dene.
- Problemli alt kümede browser companion capture prototipini dene.
- Başarı, hata sınıfı, dil/timestamp, süre ve block/rate-limit ölç.
- Unofficial erişim için A/B/C politika kararını kaydet.

Çıkış kapısı: provider sırası, retry politikası ve kabul edilen kullanım riski
belgelenmiş olmalı.

## Faz 1 — Çekirdek package ve şema

- Python package ve migration altyapısı.
- Postgres tabloları/constraint'leri.
- Provider, storage ve LLM protokolleri.
- Fake provider'larla state-machine ve idempotency testleri.

Çıkış kapısı: aynı video/membership/job tekrar işlendiğinde duplicate oluşmuyor.

## Faz 2 — Playlist sync ve transcript worker

- `sync-playlists --once`.
- `worker --once --max-jobs N`.
- Lease, retry/backoff ve `sync_runs` görünürlüğü.
- Seçilen transcript adapter zinciri.

Çıkış kapısı: aynı playlist iki kez tarandığında ikinci tur yalnız değişiklik
üretir; tek provider hatası diğer videoları durdurmaz.

## Faz 3 — Structured enrichment

- Bir video için tek JSON-schema çağrısı.
- Artifact cache key ve provenance.
- Mevcut taxonomy-ID allowlist doğrulaması.
- Proposal kuyruğu ve bir repair sınırı.

Çıkış kapısı: transcript hash değişmeden ikinci LLM çağrısı yok; uydurma category
ID kalıcılaşmıyor.

## Faz 4 — Basit kütüphane yüzeyi

- Önce CLI veya küçük Streamlit UI.
- Playlist, konu, tür, seviye, amaç ve dil filtreleri.
- Özet, transcript ve timestamp'li YouTube linkleri.

Çıkış kapısı: kullanıcı seçili koleksiyonda aradığını metadata filtreleriyle
bulabiliyor.

## Faz 5 — Arama

- Önce Postgres full-text search.
- Ölçülen ihtiyaç varsa deterministic chunking.
- Değer kanıtlanırsa pgvector/embedding.

Çıkış kapısı: ayrı bir vector altyapısı ancak full-text baseline'a karşı anlamlı
kalite kazancı gösterirse eklenir.

## Faz 6 — Governance ve ergonomi

- 20-30 proposal için batch taxonomy review.
- Browser companion/manual add.
- Daha sık trigger veya API.
- Gerekirse birden çok worker ve outbox/event görünürlüğü.

## MVP dışı

- Redis/Celery/Kafka/Temporal;
- özel sürekli daemon;
- otomatik browser/cookie/proxy ladder;
- her videoda çoklu LLM agent akışı;
- baştan vector-only arama;
- production runtime bağımlılığı olarak tools-bank.

## Portfolio release

- Reproducible local setup ve demo fixture.
- CI, benchmark ve provider decision raporu.
- Güncel SPEC/ADR/tehdit modeli.
- Screenshot veya kısa demo.
- Public remote/release yalnız kullanıcı onayıyla.
