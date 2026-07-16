# Video Library

Seçili YouTube oynatma listelerini izleyen; altyazıları alan, videoları tek bir
yapılandırılmış LLM çağrısıyla özetleyip sınıflandıran ve aranabilir kişisel bir
bilgi kütüphanesi oluşturan küçük, bağımsız servis.

Bu proje `tools-bank` veya `is-motoru` içinde çalışan bir modül değildir.
`is-motoru`dan yalnız kanıtlanmış tasarım desenlerini ödünç alır; `tools-bank`
ise geliştirme, araştırma ve review orkestrasyonu için dışarıda kalır.

## Durum

Proje şu anda tasarım ve transcript-provider araştırması aşamasındadır. İlk
uygulama kapısı, üçüncü taraf YouTube videolarında altyazı edinme yöntemlerini
ölçen transcript spike'ıdır.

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

## Doküman haritası

- [Mimari](docs/architecture.md)
- [Transcript edinme politikası ve spike](docs/transcript-acquisition.md)
- [Taksonomi ve LLM kontratı](docs/taxonomy.md)
- [Veri modeli](docs/data-model.md)
- [MVP yol haritası](docs/roadmap.md)
- [is-motoru desen envanteri](docs/is-motoru-patterns.md)
- [Karar kayıtları](docs/decisions/)
- [Açık kaynak araştırmaları](research/)

## Bir sonraki kapı

30 temsilî videoluk transcript spike tamamlanıp şu karar verilmelidir:

> Üçüncü taraf videolarda unofficial transcript adapter riskini kabul ediyor
> muyuz?

Kabul edilirse `youtube-transcript-api` birincil ve `yt-dlp` kontrollü fallback
adayıdır. Kabul edilmezse kapsam, sahip olunan videolar ile manuel transcript
importuna iner.
