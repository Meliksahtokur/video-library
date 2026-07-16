# Portfolio ve Ürün Kalitesi Standardı

Bu proje kişisel araç olsa da public profilde ciddi bir mühendislik işi olarak
görünmelidir. "Çalışan demo" tek başına yeterli değildir; kararların ve
trade-off'ların kanıtı görünür olmalıdır.

## Zorunlu kalite yüzeyleri

- Kanonik [SPEC](../SPEC.md) ve güncel ADR'ler.
- Tek komutla local kurulum ve örnek `.env.example`.
- Migration'lar ve demo seed'i.
- Dış ağ gerektirmeyen unit/integration testler.
- Ayrı opt-in canlı provider contract testleri.
- Transcript acquisition benchmark raporu.
- CI: format, lint, type check, test, migration smoke.
- Structured log ve basit metrics/health endpoint'i.
- Mimari diyagram, ekran görüntüsü ve kısa demo.
- Lisans ve third-party attribution.
- Secret/cookie/transcript sızıntısını önleyen güvenlik notu.

## Public demo verisi

Repo gerçek kişisel playlist veya tam üçüncü taraf transcriptlerini içermez.
Demo için:

- izinli/kısa fixture metinleri;
- sentetik transcript segmentleri;
- yalnız video ID/URL ve ölçüm metadata'sı;
- gerektiğinde hash/redacted hata örnekleri

kullanılır.

## Mühendislik sinyalleri

Portföyde özellikle gösterilmesi gerekenler:

1. Provider adapter ve failover tasarımı.
2. Postgres idempotency/lease testleri.
3. Transcript hash ile LLM cache tasarrufu.
4. Taxonomy allowlist + proposal governance.
5. 30 video benchmark ve provider seçim ADR'si.
6. 100/1.000/10.000 ölçek kademeleri.
7. Browser companion ile private/Watch Later probleminin temiz çözümü.
8. Full-text baseline sonrası ölçüme dayalı vector kararı.

## Release kapısı

Public remote oluşturulmadan önce:

- worktree temiz;
- CI yerelde yeşil;
- örnek config secret içermiyor;
- araştırma raporlarındaki lisanslar doğrulanmış;
- README hızlı başlangıç ve demo GIF/screenshot içeriyor;
- bilinen sınırlamalar dürüstçe listelenmiş;
- unofficial YouTube erişimi "resmi API" gibi sunulmuyor.
