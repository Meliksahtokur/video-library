# Video Library

Bir **altyazı kütüphanesi motoru**: şahsi listeler, yayıncı playlistleri, bir
kanalın tüm videoları veya verilen link listelerinden medya indirmeden topluca
altyazı alan; videoları tek bir yapılandırılmış LLM çağrısıyla özetleyip
kontrollü taksonomiyle sınıflandıran ve aranabilir kişisel bir bilgi kütüphanesi
oluşturan küçük, bağımsız servis. Bilginin ikinci hayatı (vektörleştirme,
proje başına `.md` çıktılar, lokal kütüphane) V2 kararıdır (`D-007`).

Bu proje `tools-bank` veya `is-motoru` içinde çalışan bir modül değildir.
`is-motoru`dan yalnız kanıtlanmış tasarım desenlerini ödünç alır; `tools-bank`
ise geliştirme, araştırma ve review orkestrasyonu için dışarıda kalır.

## Durum

Proje şu anda spec ve muadil-proje araştırması aşamasındadır. Kanonik ürün ve
teknik kapsam [SPEC.md](SPEC.md) içindedir. İlk uygulama kapısı, üçüncü taraf
YouTube videolarında altyazı edinme yöntemlerini ölçen transcript spike'ıdır.

## Temel kararlar

- Tek servis, tek Postgres ve başlangıçta tek worker.
- Playlist senkronizasyonu günde 1-2 kez systemd timer veya cron ile yapılır.
- Video birden çok playlistte olsa bile yalnız bir kez işlenir.
- Transcript değişmedikçe LLM yeniden çağrılmaz.
- Bir video için özet ve tüm sınıflandırmalar tek structured-output çağrısında
  üretilir.
- LLM yalnız mevcut taksonomi ID'lerini seçer; yeni kategori açmak yerine
  `taxonomy_proposal` üretir.
- Redis, Celery, Kafka, Temporal ve sürekli çalışan özel daemon MVP kapsamı
  dışındadır.
- Public/custom playlist discovery için resmi API; Watch Later/private/ad-hoc
  giriş için browser companion veya doğrudan URL importu hedeflenir.
- Mimari tek kullanıcıyla başlar, restartable batch tasarımıyla 10.000 videoya
  büyüyebilir.

## Doküman haritası

- [Kanonik spec](SPEC.md)
- [Mimari](docs/architecture.md)
- [Transcript edinme politikası ve spike](docs/transcript-acquisition.md)
- [Acquisition ve ölçek stratejisi](docs/acquisition-and-scale-strategy.md)
- [Taksonomi ve LLM kontratı](docs/taxonomy.md)
- [Veri modeli](docs/data-model.md)
- [MVP yol haritası](docs/roadmap.md)
- [Portfolio kalite standardı](docs/portfolio-quality.md)
- [Güvenlik ve gizlilik](docs/security-and-privacy.md)
- [is-motoru desen envanteri](docs/is-motoru-patterns.md)
- [Karar kayıtları](docs/decisions/)
- [Açık kaynak araştırmaları](research/)
- [Muadil proje araştırmaları](muadil-proje-araştırmaları/)

## Bir sonraki kapı

30 temsilî videoluk transcript spike tamamlanıp şu karar verilmelidir:

> Üçüncü taraf videolarda unofficial transcript adapter riskini kabul ediyor
> muyuz?

Kabul edilirse `youtube-transcript-api` ile subtitle-only `yt-dlp` ölçüm
sonucuna göre primary/fallback olur. Provider sırası henüz kararlaştırılmamıştır.
Kabul edilmezse kapsam, sahip olunan videolar ile browser/manual transcript
importuna iner.
