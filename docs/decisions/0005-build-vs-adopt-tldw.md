# ADR-0005: Build vs adopt — tldw_server denemesi

- Durum: **Accepted — Seçenek B (build)**
- Tarih: 2026-07-16 (aynı gün karara bağlandı)

## Bağlam

Gate 0 muadil araştırması (01-11) bileşen-ölçeğindeki projelere odaklanmış,
ürün-ölçeğindeki en yakın rakipleri atlamıştı. 2026-07-16 ek taraması dört
proje ekledi (raporlar 12-15). Bunlardan `rmusser01/tldw_server` (GPL-3.0,
aktif beta) playlist ingest + transkripsiyon + LLM özet + RAG chat + self-hosted
kütüphane akışıyla V1 kullanıcı değerinin tahminen %60-70'ini bugün veriyor.

"Tekeri yeniden icat etmeme" ilkesi gereği build kararı, en yakın mevcut
çözüm fiilen denenmeden kanıtlı sayılmaz.

## Öneri

Faz 1 (çekirdek package ve şema) başlamadan önce, en fazla bir gün ayrılarak:

1. `tldw_server` Docker single-user profiliyle kurulur
   (`make quickstart`).
2. Spike örneklemiyle kesişen ~10 video (manual/auto caption, TR/EN,
   captionsız en az 1) ingest edilir; mümkünse bir playlist verilir.
3. Şu sorular evet/hayır olarak kaydedilir:
   - Medya indirmeden, timestamp'li transcript edinebiliyor mu?
   - Playlist'i sürekli izleme (sync) var mı, yoksa yalnız drop-in mi?
   - Özet çıktısı timestamp evidence taşıyor mu; kaynaktaki ana dönülebiliyor mu?
   - Sınıflandırma kontrollü/sürümlü mü, yoksa serbest metin mi?
   - Artifact/provenance (model, prompt, girdi hash) izlenebilir mi?
   - Kurulum + işleyiş operasyonel yükü kişisel kullanım için kabul edilebilir mi?
4. Sonuç bu ADR'ye işlenir.

## Karar seçenekleri

- **A — Adopt:** İhtiyaç tldw'nin verdiğiyle karşılanıyorsa `video-library`
  implementasyonu durdurulur veya kapsamı tldw'nin vermediği dar katmana
  indirilir.
- **B — Build (varsayılan hipotez):** Transcript-first politika, taxonomy
  governance, playlist sync, provenance ve portföy hedefi karşılanmıyorsa
  build devam eder; bu ADR farklılaşmanın kanıt kaydı olur.
- **C — Koexist:** tldw RAG/chat için yan araç olarak kullanılır; bizim servis
  yalnız kendi ayırt edici katmanlarını üretir.

## Sınırlar

- tldw_server GPL-3.0'dır; D-005 (lisans) kararından bağımsız olarak kod
  kopyalanmaz. Desen ve ürün davranışı incelemesi serbesttir.
- Deneme, transcript spike'ının (Faz 0B) yerine geçmez; spike unofficial
  provider ölçümüdür, bu deneme ürün kapsam karşılaştırmasıdır.

## Sonuç — Karar (2026-07-16)

Kullanıcı ürün kapsamını netleştirdi ve **B (build)** seçildi; karar deneme
yerine kapsam netleşmesiyle kapandı:

- Çekirdek ihtiyaç bir **altyazı kütüphanesi motoru**: şahsi listeler, yayıncı
  playlistleri, kanal-bulk ve link listelerinden **medya indirmeden toplu**
  altyazı edinme + LLM özet + kontrollü taksonomi.
- İncelenen hiçbir ürün bu kombinasyonu vermiyor: `tldw_server` ASR-ağırlıklı
  ve taksonomi governance'sız; `yt-fts` terk edilmiş ve enrichment'sız;
  `Karakeep` transcript-derinliksiz; `TubeArchivist` download-first.
- Bilgi çıkış katmanı (vector / `.md` anayasa / lokal kütüphane) bilinçli
  olarak V2'ye ertelendi (`D-007`); öncelik motorun sağlamlığı.

tldw_server'ın Docker denemesi zorunlu kapı olmaktan çıktı; ileride RAG/chat
yüzeyi için **koexist (C)** değerlendirmesi olarak opsiyonel kalır. Gate 0 bu
kararla tam kapanmıştır.
