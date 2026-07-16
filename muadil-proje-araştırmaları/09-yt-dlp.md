# yt-dlp

- URL: https://github.com/yt-dlp/yt-dlp
- Branch/HEAD: `master` / `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8`
- İncelenen commit tarihi: 2026-07-14
- Lisans: Unlicense (`LICENSE` mevcut)
- Stack: Python package/CLI, çok geniş extractor ekosistemi
- GitNexus: 16.729 node, 60.006 edge, 628 cluster, 300 flow sınırı
- Yaklaşık test dosyası: 93; 13 CI workflow

## İlgili yetenekler

- Playlist/channel discovery: `--flat-playlist` / `extract_flat`.
- Manual subtitles: `--write-subs`.
- Auto captions: `--write-auto-subs`.
- Dil seçimi: `--sub-langs`, regex ve `all`.
- Medya indirmeden related file: `--skip-download`.
- Subtitle request pacing: `--sleep-subtitles` ve `--sleep-requests`.
- PO token context: `youtube:po_token=...subs+TOKEN` ve provider pluginleri.
- Restart yardımı: download archive; bizim canonical job store'un yerini almaz.

Kaynak kanıtı:

- `yt_dlp/YoutubeDL.py::process_subtitles`
- `yt_dlp/YoutubeDL.py` archive/extract-flat yolları
- `yt_dlp/options.py`
- YouTube extractor modülleri

## “Tek subtitle” açıklaması

`subtitleslangs` verilmezse `process_subtitles` varsayılan preference zincirinden
ilk uygun dili `[:1]` ile seçer. Bu hard limit değildir. `--sub-langs
"tr,en.*,de"` veya `all` birden fazla track seçer.

`--concurrent-fragments` varsayılan `1`, subtitle/video concurrency'si değil
DASH/HLS fragment download concurrency'sidir. Playlist/video düzeyinde worker
pool'u uygulama yönetmelidir.

## Doğrudan kullanım biçimi

İki seçenek:

1. Python API: info dict ve exception'lara daha yakın, fakat internal şekillere
   daha fazla bağlı.
2. Subprocess CLI: process isolation, timeout/kill ve sürümleme daha temiz;
   temp output parsing gerekir.

MVP için subtitle-only subprocess adapter daha güvenli sınırdır:

```text
yt-dlp --skip-download --write-subs --write-auto-subs
       --sub-langs POLICY --sub-format vtt/json3 --no-playlist URL
```

Temp dizin job ID ile ayrılır; çıktı boyutu ve dosya sayısı sınırlandırılır,
cleanup her sonuçta çalışır.

## Güçlü yanlar

- Çok aktif bakım ve geniş test/CI.
- YouTube değişikliklerine hızlı uyum ekosistemi.
- Discovery, metadata, subtitle ve gerektiğinde audio aynı adapter ailesinde.
- Manual/auto ve çoklu language track.

## Riskler

- Büyük dependency ve geniş attack surface; pluginler otomatik yüklenebilir.
- `YTDLP_NO_PLUGINS` veya explicit güvenilir plugin policy gerekir.
- PO token/cookie/proxy operasyonu karmaşıklaşabilir.
- Tek bir yt-dlp çağrısına discovery + transcript + media sorumluluğunu yığmak
  hata izolasyonunu bozar.

## Hüküm

Direct ikinci provider ve discovery fallback'i olarak doğrudan kullanılabilir.
Her yetenek ayrı adapter/komut policy'siyle sınırlandırılmalı; ana domain modeli
yt-dlp info dict olmamalıdır.
