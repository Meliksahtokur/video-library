# Ölçüm Fixture'ları (Faz 0B)

Transcript spike'ının ölçüm kümesi `transcript-sample-v1.json` dosyasında
dondurulmuştur. Manifest, kullanıcının kişisel listesinden örneklendiği için
**repoya konmaz** (gitignored, yalnız lokalde durur); bu dizinde yalnız şema ve
seçim kriterleri belgelenir. Spike raporları video kimliği içermeden, sınıf
bazında (başarı oranı, hata sınıfı, gecikme dağılımı) yazılır.

## Manifest şeması

```json
{
  "fixture_version": "transcript-sample-v1",
  "frozen_at": "YYYY-MM-DD",
  "source": { "type": "playlist | channel | link_list", "...": "kaynak kimliği (lokal)" },
  "scenario_coverage": { "channel_bulk_sequential": "...", "known_gaps": ["..."] },
  "thresholds_frozen": {
    "combined_retrieval_success": ">=90%",
    "primary_provider_success": ">=80%",
    "p95_latency_per_video": "<20s"
  },
  "videos": [
    {
      "position": 1,
      "youtube_video_id": "...",
      "title": "...",
      "channel": "...",
      "duration": "MM:SS",
      "expected": { "language": "en", "captions": "unverified" }
    }
  ]
}
```

## v1 kümesinin özellikleri (kimliksiz özet)

- 30 video, tamamı **tek kanaldan** — roadmap'in şart koştuğu "tek kanaldan
  ardışık toplu çekim" senaryosunu kümenin tamamı karşılar; block/rate-limit
  davranışı 30 videoluk ardışık yük altında ölçülür.
- Dil: İngilizce; süre aralığı ~16–52 dk; yayın tarihi aralığı ~10 ay.
- Bilinen boşluklar (v1'de kabul edildi, spike raporunda not düşülür):
  captionsız video yok, Türkçe içerik yok, 60 dk üzeri video yok,
  age-restricted durumu doğrulanmadı. Gerekirse `transcript-sample-v2`
  bu sınıfları ekler.

## Kurallar

- Eşikler ölçümden **önce** donduruldu; sonuçlara göre değiştirilemez
  (değişecekse yeni fixture sürümü + gerekçe kaydı gerekir).
- Aynı fixture sürümü üzerinde tüm adaylar (`youtube-transcript-api`,
  subtitle-only `yt-dlp`, gerekirse browser companion) ölçülür ki sonuçlar
  karşılaştırılabilir olsun.
- Manifest'e video eklemek/çıkarmak fixture sürümünü artırır; `-v1` dosyası
  dondurulduktan sonra değişmez.
