# MVP Yol Haritası

Ürün çekirdeği bir **altyazı kütüphanesi motorudur**: kullanıcının şahsi
listeleri, yayıncı playlistleri, bir kanalın tüm videoları veya verilen link
listelerinden **medya indirmeden, topluca** altyazı edinir; LLM altyazıları
okuyup özetler ve kontrollü taksonomiyle sınıflandırır; kullanıcı özetleri
okur ve kütüphanede arar.

Edinilen bilginin ikinci hayatı (vektörleştirme, proje başına `.md`
anayasa/mimari karar dosyaları, lokal bilgi kütüphanesi) **V2 kararıdır** ve
motor sağlamlaşmadan verilmez (`D-007`).

Her faz bir sonraki fazın harcamasını haklı çıkaran kanıt üretir.

## Faz 0A — Muadil proje ve provider araştırması *(tamamlandı)*

- En yakın açık kaynak projeler klonlanıp kaynak kod/GitNexus ile incelendi
  (raporlar 01-11); ürün-ölçeği muadiller web temelli eklendi (12-15).
- Lisanslar kaydedildi; build kararı ADR-0005 ile verildi: hiçbir mevcut ürün
  subtitle-only toplu edinme + kontrollü taksonomi kombinasyonunu vermiyor.

## Faz 0B — Transcript spike

- 30 temsilî video kümesini dondur; küme, tek kanaldan ardışık çekilen bir alt
  grup içermeli (toplu çekim ana kullanım senaryosudur, block/rate-limit
  davranışı ardışık yükte ölçülmeli).
- `youtube-transcript-api` ve subtitle-only `yt-dlp` adapter prototiplerini dene.
- Problemli alt kümede browser companion capture prototipini dene.
- Başarı, hata sınıfı, dil/timestamp, süre ve block/rate-limit ölç.
- Unofficial erişim için A/B/C politika kararını kaydet.

Çıkış kapısı: provider sırası, retry politikası ve kabul edilen kullanım riski
belgelenmiş olmalı.

## Faz 1 — Çekirdek package ve şema

- Python package ve migration altyapısı.
- Postgres tabloları/constraint'leri; kaynak modeli `source_type`
  (`playlist | channel | link_list`) ile playlist'e normalize edilir
  (kanal = uploads playlist'i).
- Provider, storage ve LLM protokolleri.
- Fake provider'larla state-machine ve idempotency testleri.

Çıkış kapısı: aynı video/membership/job tekrar işlendiğinde duplicate oluşmuyor.

## Faz 2 — Kaynak sync ve toplu altyazı edinme

Motorun kalbi bu fazdır; kullanıcının dört giriş türünün tamamını kapsar:

- `sync --once`: konfigüre playlist **ve kanal** kaynaklarını tarar
  (kanal, uploads playlist'i olarak; resmi API veya `yt-dlp --flat-playlist`).
- `ingest URL_OR_ID... | --file links.txt`: link listelerinden toplu import.
- Şahsi/private listeler: OAuth adapter (opsiyonel) veya browser/manuel
  export importu; `Watch Later` yalnız manuel/companion yoluyla.
- `worker --once --max-jobs N`: subtitle-only transcript worker.
- Restartable batch manifest, lease, retry/backoff ve `sync_runs` görünürlüğü
  — yüzlerce videoluk backlog kesintiden sonra kaldığı yerden devam eder.
- **Tekrar tarama ucuz ve görünürdür:** aynı kaynak aylar sonra yeniden
  tarandığında var olan videolar (unique `youtube_video_id` + değişmemiş
  transcript hash) pas geçilir — ne transcript yeniden çekilir ne LLM çağrılır
  — ve kullanıcıya sync özeti raporlanır: görülen / yeni / zaten vardı
  (atlandı) / kaldırılmış sayıları (`sync_runs`'tan).
- Seçilen transcript adapter zinciri (Faz 0B kararı).

Çıkış kapısı: kullanıcının gerçek listelerinden/kanallarından en az birkaç yüz
videoluk altyazı backlog'u, bounded batch'lerle ve hiçbir medya dosyası
indirilmeden tamamlanıyor; aynı kaynak iki kez tarandığında ikinci tur yalnız
değişiklik üretir; tek provider hatası diğer videoları durdurmaz.

## Faz 3 — Structured enrichment

- Bir video için tek JSON-schema çağrısı: özet + taksonomi sınıflandırması.
- Artifact cache key ve provenance.
- Mevcut taxonomy-ID allowlist doğrulaması.
- Proposal kuyruğu ve bir repair sınırı.

Çıkış kapısı: transcript hash değişmeden ikinci LLM çağrısı yok; uydurma category
ID kalıcılaşmıyor.

## Faz 4 — Basit kütüphane yüzeyi

- Önce CLI; sonra küçük server-rendered UI.
- Playlist/kanal, konu, tür, seviye, amaç ve dil filtreleri.
- Özet, transcript ve timestamp'li YouTube linkleri.

Çıkış kapısı: kullanıcı seçili koleksiyonda aradığını metadata filtreleriyle
bulabiliyor ve özetleri akıcı biçimde okuyabiliyor.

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

## V2 — Bilgi çıkış katmanı *(karar verilmedi, D-007)*

Motor sağlamlaştıktan sonra ayrı değerlendirilecek seçenekler; şimdiden hiçbir
altyapı taahhüdü yapılmaz:

- pgvector/embedding ile öğrenilenlerin vektörleştirilmesi (Faz 5 kapısına tabi);
- proje başına `.md` çıktılar: anayasa, mimari kararlar, ders çıkarımları;
- doğrudan lokal bilgi kütüphanesi/export yüzeyi.

Veri modeli bu seçeneklerin hepsine hazırdır: timestamp'li segmentler,
artifact JSON ve provenance korunduğu için çıkış katmanı sonradan eklenebilir.

**Eğilim — adopt, build değil (2026-07-16 taraması):** markdown klasörünü
bilgi tabanı olarak tüketen olgun hazır araçlar mevcut ve aktif:
AnythingLLM (MIT, 63k★), Open WebUI knowledge (145k★), Khoj (AGPL, 35k★),
basic-memory (MCP, AGPL). Reor arşivlenmiş (elenmiş). Bu yüzden V1'in bu
katmana tek taahhüdü, öngörülebilir klasör ağacında temiz `.md` export
üretmektir; birleştirme/chat/RAG yüzeyi hazır araçlara bırakılır. Kelime
bazlı arama (`rg`/grep) aynı export üzerinde bedavaya çalışır.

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
