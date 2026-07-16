# Muadil Proje Araştırmaları

Bu klasör, `video-library` ile aynı veya komşu problemleri çözen projelerin
kaynak kod temelli incelemesidir. README pazarlama iddiaları tek başına kanıt
sayılmaz; her rapor klonlanan commit, lisans, GitNexus graph ve exact
file/function incelemesini ayırır.

## Yöntem

1. Repo `--depth 1` ile `/tmp/video-library-peer-research-20260716b` altına
   klonlandı.
2. Branch, HEAD, commit tarihi ve lisans dosyası kaydedildi.
3. GitNexus 1.6.9 ile indekslendi ve hedefli flow/symbol sorguları çalıştırıldı.
4. Transcript acquisition, retry, queue, storage, LLM, browser ve test akışları
   kaynak kodda doğrulandı.
5. Sonuç `doğrudan kullan`, `adapter olarak kullan`, `deseni uyarla`,
   `yalnız ilham`, `kullanma` olarak sınıflandırıldı.

Canlı YouTube fetch benchmarkı bu klasörün kapsamında değildir; o çalışma
[transcript spike planında](../research/transcript-spike-plan.md) yapılacaktır.

## Raporlar

- [Karşılaştırma matrisi](00-karsilastirma-matrisi.md)
- [steipete/summarize](01-steipete-summarize.md)
- [lifesized/youtube-transcriber](02-youtube-transcriber.md)
- [SubtideX](03-subtidex.md)
- [video-chapters-extension](04-video-chapters-extension.md)
- [mcptube](05-mcptube.md)
- [BiliSum](06-bilisum.md)
- [youtube-summarizer](07-youtube-summarizer.md)
- [youtube-transcript-api](08-youtube-transcript-api.md)
- [yt-dlp](09-yt-dlp.md)
- [Hosted API ve 10.000 video](10-hosted-api-ve-10000-video.md)
- [Benimseme planı](11-bizim-icin-benimseme-plani.md)

Ürün-ölçeği muadiller (2026-07-16 eki; kaynak kod klonu + GitNexus **yapılmadı**,
web/doküman temelli ön inceleme — yöntem farkı her raporda işaretlidir):

- [tldw_server](12-tldw-server.md) — en yakın ürün rakibi; ADR-0005 kapısı
- [yt-fts](13-yt-fts.md) — FTS + timestamp link referansı (Unlicense)
- [Karakeep](14-karakeep.md) — bookmark + AI tag komşu ürünü (AGPL)
- [TubeArchivist](15-tubearchivist.md) — download-first arşiv komşusu (GPL)

## Genel hüküm

Tek bir projeyi fork etmek doğru değil. En güçlü bileşim:

- direct adapter dependency: `youtube-transcript-api`;
- ikinci direct adapter/subprocess: `yt-dlp` subtitle-only;
- provider policy, diagnostics ve cache deseni: `steipete/summarize`;
- browser companion tabanı: SubtideX'in MIT lisanslı extraction fikirleri;
- extension → server segment fast-path ve MCP yüzeyi: `youtube-transcriber`
  tasarımı, kod kopyalamadan;
- tek structured LLM geçişi: mcptube deseni, bizim taxonomy allowlist ile;
- ASR exception path: BiliSum'ın subprocess/chunk/retry deseni.

`youtube-transcriber` AGPL, `video-chapters-extension` GPL ve
`youtube-summarizer` lisanssız olduğu için kodları varsayılan olarak kopyalanmaz.
Aynı politika `tldw_server`/`TubeArchivist` (GPL) ve `Karakeep` (AGPL) için de
geçerlidir; `yt-fts` (Unlicense) seçici kod reuse'a açıktır.

Build kararının kendisi artık ek bir kapıya bağlıdır: en yakın ürün rakibi
`tldw_server` fiilen denenmeden "bunu yapan yok" hükmü verilmez. Bkz.
[ADR-0005](../docs/decisions/0005-build-vs-adopt-tldw.md).
