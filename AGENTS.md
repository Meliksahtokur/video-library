# Agent Instructions

Bu repo bağımsız `video-library` servisidir.

Kanonik ürün ve teknik kapsam `SPEC.md` içindedir. Bir değişiklik spec veya
Accepted ADR ile çelişiyorsa önce karar dokümanı güncellenir.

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
