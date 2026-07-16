# BiliSum

- URL: https://github.com/lycohana/BiliSum
- Branch/HEAD: `master` / `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f`
- İncelenen commit tarihi: 2026-06-25
- Lisans: MIT (`LICENSE` mevcut)
- Stack: Python workspace + FastAPI/service + desktop/web; SQLite/Chroma
- GitNexus: 5.246 node, 16.287 edge, 261 cluster, 300 flow sınırı
- Yaklaşık test dosyası: 46; 6 CI workflow

## Gerçek YouTube akışı

Önceki araştırma BiliSum'ı YouTube için subtitle-first diye tanımlamıştı; kaynak
kod bunu doğrulamıyor.

`packages/core/src/video_sum_core/pipeline/real.py::_run_from_url`:

```text
normalize URL + yt-dlp probe
    -> platform Bilibili ise subtitle API dene
    -> platform YouTube ise bu adım atlanır
    -> audio download
    -> configured ASR
    -> transcript snapshot
    -> summary
    -> optional visual note
```

Dolayısıyla bu committe YouTube caption adapter'ı değil, YouTube audio/ASR
pipeline'ıdır.

## Güçlü yanlar

- Local Whisper, FunASR, SiliconFlow ve multimodal ASR provider'ları.
- Uzun audio için configurable chunk süresi ve concurrency.
- Native-crash riski olan ASR'ı ayrı subprocess'te çalıştırma.
- Progress dosyası ve output artifact ile subprocess sonucunu taşıma.
- Transport error ile semantic/provider error'ı ayrı retry etme.
- Transcript task inputuyla mevcut transcripti yeniden ASR yapmadan özetleme.
- Task history, export ve local-first knowledge index.
- MIT lisansı ve anlamlı CI/test yüzeyi.

## Bizim için alınacaklar

- Caption olmayan videolar için ayrı `AsrProvider` protokolü.
- Audio bir kez indirilip provider fallback'lerinde yeniden kullanılması.
- Uzun media chunk/checkpoint ve bounded concurrency.
- ASR subprocess crash isolation.
- Transcript snapshot'ı enrichment'tan önce kalıcılaştırma.

## Alınmaması gerekenler

- YouTube videosunda transcript aramadan otomatik audio download.
- Çin/Bilibili odaklı service ve desktop runtime'ın tamamı.
- V1'de Chroma, VLM, screenshot ve mind-map yüzeyleri.
- Platforma özel dev pipeline'ı dependency yapmak.

## Doğrudan kullanılabilir mi?

Servis olarak entegre etmek aşırı ağırdır. ASR exception worker'ı gerektiğinde
MIT lisanslı subprocess/chunk fikirleri seçici biçimde uyarlanabilir.

## Hüküm

Transcript acquisition için muadil değil; captionsız videolardaki opt-in ASR
son çare yolu için en iyi Python referansı.
