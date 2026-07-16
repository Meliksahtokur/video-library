# ADR-0001: Bağımsız küçük servis

- Durum: Accepted
- Tarih: 2026-07-16

## Bağlam

Video ingestion, transcript edinme ve kişisel bilgi kütüphanesi; `is-motoru`
ilan pipeline'ından ve `tools-bank` multi-agent control-plane'inden farklı yaşam
döngüsü, veri modeli ve operasyonel risklere sahiptir.

## Karar

Sistem `/home/melik/video-library` altında bağımsız repo ve deploy birimi olur.
`is-motoru`dan desenler yeniden uygulanabilir; runtime importu yapılmaz.
`tools-bank` yalnız geliştirme/review orkestrasyonunda kalır.

## Sonuçlar

- Sınırlar ve dependency graph sade kalır.
- Transcript-provider deneyleri diğer sistemlerin runtime'ını etkilemez.
- Bazı protocol/idempotency fikirleri küçük miktarda yeniden uygulanır.
- Ayrı migration, deploy ve gözlemlenebilirlik yüzeyi gerekir.
