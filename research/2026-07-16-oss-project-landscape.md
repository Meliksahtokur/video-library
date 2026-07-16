# Açık Kaynak Proje İncelemesi

> Durum: **Tarihsel ilk tarama.** Daha geniş ve kaynak-kod temelli güncel
> inceleme [muadil-proje-araştırmaları](../muadil-proje-araştırmaları/) altında
> kanoniktir. Bu dosyadaki provider sırası veya BiliSum/mcptube davranışı karar
> kanıtı olarak kullanılmamalıdır.

- Tarih: 2026-07-16
- Araştırmacı: Goose `deepseek-v4-flash`, Codex doğrulama/review
- Çalışma alanı: `/tmp/video-library-oss-research-20260716`
- Durum: Kaynak ve GitNexus incelemesi tamamlandı

## Sonuç

Beş repo içinde bütün hedef akışı doğrudan ve güvenilir biçimde karşılayan tek
bir proje bulunmadı. En verimli yaklaşım küçük bir servis kurup dar parçaları
ödünç almaktır:

- transcript için `youtube-transcript-api` ve `yt-dlp` adapter'larını ampirik
  spike ile yarıştır;
- playlist metadata/discovery için resmi API veya gerektiğinde yt-dlp'nin flat
  extraction özelliğini ayrı adapter olarak değerlendir;
- `mcptube`un tek LLM geçişi ve transcript timestamp'lerini koruyan extractor
  sınırını örnek al;
- `BiliSum`ın çok-provider ASR ve bounded retry desenini yalnız transcript
  bulunamadığında opt-in fallback için sakla;
- `framedex`in vision pipeline'ını MVP dışında bırak.

Araştırma taslağı provider sırasını iki farklı yerde ters yazdığı için sıra
henüz mimari karar değildir. `youtube-transcript-api`nin hafifliği ile
`yt-dlp`nin daha geniş extraction yüzeyi 30 videoluk spike'ta ölçülmelidir.

## İncelenen kısa liste

| Repo | İncelenen HEAD | Lisans | Bu proje için rol |
|---|---|---|---|
| `yt-dlp/yt-dlp` | `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8` | Unlicense | playlist/subtitle-only adapter adayı |
| `jdepoix/youtube-transcript-api` | `72d79711ec4db95262660029b4d63298b0820502` | MIT | hafif transcript adapter adayı |
| `0xchamin/mcptube` | `e619bc1c0ab425ecb7b214819b9f434fdf4809a3` | metadata MIT, dosya eksik | ingestion ve tek-geçişli enrichment deseni |
| `lycohana/BiliSum` | `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f` | MIT | YouTube audio/ASR exception-path deseni |
| `Simbastack-hq/framedex` | `9afc678753f330d0dcf0901f2676fa78920b2552` | MIT | gelecekteki local-video/vision referansı |

Lisans dosyası bulunmayan veya lisans metadata'sı çelişkili projeden durum
doğrulanmadan kod kopyalanmamalıdır.

## Doğrulanmış kaynak bulguları

### `yt-dlp`

- `yt_dlp/YoutubeDL.py::process_subtitles` manual ve auto caption kümelerinden
  dil/format tercihi yapar.
- `writesubtitles`, `writeautomaticsub`, `subtitleslangs` ve
  `subtitlesformat` seçenekleri subtitle-only akışı mümkün kılar.
- Çıktıda manual `subtitles`, otomatik `automatic_captions` olarak ayrılır.
- Playlist/channel extraction kabiliyeti transcript edinmeden ayrı bir adapter
  yüzeyi olarak kullanılabilir.

Ödünç alınacak fikir: zengin upstream extractor'ı kendi domain modelimizin
arkasında tutmak. Ham yt-dlp info dict'ini veri modeline sızdırmamak.

### `youtube-transcript-api`

- `YouTubeTranscriptApi.fetch()` timestamp'li snippet'ler döndürür.
- `list()` üzerinden manual/generated transcript seçimi yapılabilir.
- `FetchedTranscript.is_generated` provenance için doğrudan yararlıdır.
- `_errors.py` içinde disabled, unavailable, blocked, age-restricted,
  not-found ve token-required gibi ayrıştırılabilir hata sınıfları vardır.
- Playlist discovery sunmaz; tek video transcript işine odaklıdır.

Ödünç alınacak fikir: upstream exception sınıflarını ortak provider hata
taksonomisine kayıpsız çevirmek.

### `mcptube`

- `src/mcptube/ingestion/youtube.py`, yt-dlp ile `skip_download=True`, manual ve
  auto subtitle, JSON3 parsing ve timestamp'li segment üretimi yapar.
- `src/mcptube/service.py::add_video` extract, save, classify ve wiki ingest
  adımlarını sıralar; `exists()` ile basit idempotency uygular.
- Wiki engine tek LLM geçişinde özet, timestamp, entity, topic ve concept
  çıkarır.
- SQLite/FTS5 ve ayrıca Chroma katmanı bulunur.

Ödünç alınacak fikir: tek structured LLM çağrısı ve timestamp kanıtları.
Doğrudan alınmayacaklar: lisans dosyası doğrulanmamış kod, SQLite idempotency'nin çok-worker
garantisi olarak kabulü ve ilk günden wiki/vector karmaşıklığı.

### `BiliSum`

- `packages/core/src/video_sum_core/pipeline/real.py` yalnız Bilibili için
  subtitle-first davranır; YouTube URL'sinde audio indirip ASR çalıştırır.
- yt-dlp probe, ASR retry ve uzun ses için chunk yaklaşımı içerir.
- Local Whisper/FunASR ve API tabanlı provider'ları tek pipeline altında toplar.
- Knowledge service Chroma ile özet/chapter/note parçaları indeksler.

Ödünç alınacak fikir: ASR provider protokolü ve uzun medya için bounded chunk
işleme. MVP'de ASR otomatik varsayılan, Chroma veya agentic RAG alınmaz.

### `framedex`

Yerel video dosyalarında ffprobe/Whisper, frame sampling ve vision backend'leri
kullanır. YouTube playlist/transcript problemiyle doğrudan örtüşmez. İleride
altyazısız local video veya görsel bölümleme ihtiyacı doğarsa referans olabilir.

## Keşfedilen fakat klonlanmayan adaylar

`edit-mind`, `chubbyskills`, `yt-bulk-subtitles-downloader`, `youtube-skills`,
`youtube-rag-scraper`, `youtube_summarizer` ve `langchain_yt_tools` tarandı.
Çoğu tek fonksiyonlu wrapper, local-video odaklı, düşük aktiviteli/lisanssız ya
da gereğinden genel RAG/UI projesi olduğu için ilk beşe girmedi. Transcript
spike sırasında bulk subtitle aracının hata/rate-limit davranışı ayrıca
karşılaştırılabilir, fakat production dependency adayı değildir.

## Araştırma taslağına review düzeltmeleri

1. **Provider sırası kanıtlanmış değil.** Taslak hem yt-dlp-first hem
   youtube-transcript-api-first sırası verdi. ADR-0002 spike sonucunu bekler.
2. **Proxy varsayılan değildir.** Cloud IP blocking olasılığı ölçülmeli; baştan
   residential proxy kurmak veya kullanıcı cookie'si kullanmak önerilmiyor.
3. **Telif/hukuk derecesi verilmedi.** Transcriptin kişisel kullanımının riski
   "low" diye kaynak olmadan sınıflandırılamaz. Kullanım koşulları ayrı karar
   ve gerekiyorsa hukuk değerlendirmesi ister.
4. **Official API hükmü daraltıldı.** Sahiplik/yetki kısıtları nedeniyle üçüncü
   taraf genel transcript kaynağı sayılmıyor; kesin davranış resmi doküman ve
   canlı spike ile doğrulanacak.
5. **Vector DB erken.** Chroma desenleri ilginçtir fakat full-text baseline ve
   ölçülmüş ihtiyaçtan önce seçilmez.
6. **ASR son çaredir.** Ses indirme, maliyet ve politika nedeniyle otomatik
   fallback değil açık opt-in'dir.

## Bu incelemenin mimariye etkisi

- Adapter protokolü korunmalı; hiçbir upstream library domain modeline
  sızmamalı.
- Transcript sonucu provider, language, generated/manual, segmentler ve hash
  taşımak zorunda.
- Provider `not_found`, `retryable_error` ve `terminal_error` ayrımı yapmalı.
- Enrichment tek structured çağrı olmalı; mcptube'un serbest topic/entity
  üretimi yerine sabit taxonomy ID allowlist + proposal governance uygulanmalı.
- Arama önce Postgres full-text; embedding daha sonra ölçülmeli.

## GitNexus eki

Beş repo GitNexus 1.6.9 ile başarıyla indekslendi. Yapısal akışlar ve araç
sınırları [ayrı raporda](2026-07-16-gitnexus-analysis.md) kayıtlıdır.

## Açık işler

- Resmi YouTube API/captions davranışını primary docs ile karar kaydına bağla.
- 30 videoluk örneklem ve pass/fail eşiklerini sonuçlardan önce dondur.
- Her iki unofficial adapter için aynı error taxonomy ve fixture setiyle spike
  harness'i kur.
