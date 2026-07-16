# `is-motoru` Desen Envanteri

Kaynak snapshot: `/home/melik/is-motoru`, commit `d24f0b6` (2026-07-16 yerel
inceleme). Bu yollar tasarım kanıtıdır; `video-library` bu repoyu runtime'da
import etmez.

## Alınacak desenler

- Yapılandırılmış LLM provider protokolü:
  `src/is_motoru/protocols.py` içindeki `AIProvider.structured_extract`.
- Adapter, storage ve callback sınırlarının Protocol ile ayrılması.
- Kural önce, anahtar kelime fallback sonra, açık fallback kategorisi:
  `src/is_motoru/intelligence/categorize.py`.
- Normalize içerikten hash üretme ve tekrar işlemeyi kesme fikri.
- Kaynak/öğe bazlı hata izolasyonu ve sayımlı sonuç:
  `scripts/run_pipeline.py` içindeki `_run_source_config`.

## Doğrudan alınmayacak parçalar

- İlan alanına özgü `EnrichedJob`, compensation ve source modelleri.
- Fetch Ladder ve anti-bot/browser katmanları.
- Mevcut pipeline runner.
- `SourceConfig.cron_schedule`: alan mevcut olsa da gerçek scheduler
  uygulanmamış. Bkz. `src/is_motoru/models.py` ve
  `docs/pipeline-notes.md` "Schedule / cron yok" notu.
- İki adımlı `check_content_hash` + upsert yenilik tespiti. Kaynak kodun kendi
  notuna göre tek süreç için yeterli, çok süreçte yarışa açık. Bkz.
  `src/is_motoru/store/supabase_store.py::upsert_job`. Burada atomik Postgres
  constraint/upsert kullanılacak.

## Tools-bank sınırı

Kaynak snapshot: `/home/melik/tools-bank`, commit `b97d794`.
`scripts/event_bus.py` kendisini passive JSONL log ve wake-up trigger olarak
tanımlar; mailbox/registry state'ini okumakla yetinir. Bu nedenle MVP executor
veya scheduler yapılmaz. İleride yalnız event adı, bounded payload ve derived
status desenleri ödünç alınabilir.
