# Agent Instructions

Bu repo bağımsız `video-library` servisidir.

Kanonik ürün ve teknik kapsam `SPEC.md` içindedir. Bir değişiklik spec veya
Accepted ADR ile çelişiyorsa önce karar dokümanı güncellenir.

## Çekirdek/araç sınırı (ADR-0006)

Bu ayrım bu repoda en sık ihlal edilen şeydir; kod yazmadan önce oku.

- **Çekirdek = taksonomi mekanizması + provenance + idempotency/state.**
  Değişmezler burada yaşar. Çekirdek dili **Python**, pazarlıksız.
- **Araç = scrape adapter'ları ve LLM.** İkisi de değiştirilebilir sağlayıcı.
  LLM çekirdek *değildir*; çekirdek olan şey LLM'e güvenmeyen taraftır.
- **Polyglot kuralı:** sınır çekirdek bilgisi taşımıyorsa dil serbesttir
  (yt-dlp: serbest; browser companion: JS, mecburen; proxy-arkası worker: Go,
  ölçek gelirse). Şema/idempotency/taksonomi bilen hiçbir bileşen çekirdek
  dışına, hiçbir dilde çıkarılmaz.
- Idempotency, provenance veya taksonomi kurallarını çekirdek dışında
  **yeniden uygulama**. Tek invariant, tek uygulama.
- Yeni bir dil sınırı ancak ADR ile gerekçelendirilerek eklenir.

## Çalıştırma modeli (ADR-0007)

- **Ana yol trigger.** cron/systemd/WebSub yalnızca aynı giriş noktasının
  farklı çağıranlarıdır — daemon, scheduler servisi veya helper binary yazma.
- Yeni video takibi: RSS feed + cron (10-15 dk) + periyodik tam reconcile.
  WebSub ertelendi (inbound HTTPS yok, CGNAT).
- Dış yüzey: HTTP API + MCP, **tek operasyon kümesi üzerinde iki transport**.
  Façade'lara iş mantığı koyma.

## Sınırlar

- `tools-bank` runtime bağımlılığı ekleme. Yalnız geliştirme/review
  orkestrasyonunda kullanılabilir.
- `is-motoru` kodunu doğrudan import etme. Uygun protokol, idempotency ve hata
  izolasyonu desenlerini bu servise uyarlayarak uygula.
- İlk transcript spike tamamlanmadan queue, vector DB veya ağır UI kurma.
- Yeni secret, cookie veya tokenı repoya yazma.
- Unofficial YouTube erişimini sessizce varsayılanlaştırma; provider ve risk
  metadata'sını kalıcılaştır.
- Muadil proje incelemelerini `muadil-proje-araştırmaları/` altında, proje
  başına kaynak/commit/lisans ve exact file/function kanıtıyla tut.

## Uygulama ilkeleri

- Source code, code comments, CLI/user-facing output, and newly written
  technical documentation must be in English. The final LLM-generated content
  may be Turkish when requested by the user.

- Python package: `src/video_library/`
- Testler: `tests/`
- Postgres constraint'leri idempotency'nin ana kaynağıdır.
- İşler lease + bounded retry ile çalışır.
- Her LLM artifact'ında model, prompt/schema sürümü, input hash ve taxonomy
  sürümü saklanır.
- LLM yalnız mevcut taxonomy ID'lerini seçebilir; uyumsuz içerik proposal olur.
- Transcript segmentleri timestamp bilgisini korur.
- Kişisel veri, tam transcript, cookie veya OAuth tokenı test fixture'ı olarak
  commit etme.

## Git

Yerel commit yapılabilir. Push ve remote oluşturma ayrı kullanıcı onayıdır.
