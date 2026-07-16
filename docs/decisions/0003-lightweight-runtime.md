# ADR-0003: Hafif polling ve Postgres job tablosu

- Durum: Accepted
- Tarih: 2026-07-16

## Karar

MVP; `sync-playlists --once` ve `worker --once` komutlarından, tek Postgres'ten
ve günde 1-2 systemd timer/cron çağrısından oluşur. Redis, Celery, Kafka,
Temporal ve özel bir daemon eklenmez.

## Gerekçe

Beklenen kişisel kütüphane ölçeğinde doğruluk; queue throughput'undan daha
önemlidir. Postgres unique constraint, lease ve retry alanları hem idempotency
hem operatör görünürlüğü sağlar. Daha ağır runtime yalnız ölçülmüş backlog veya
latency ihtiyacı oluşursa değerlendirilir.
