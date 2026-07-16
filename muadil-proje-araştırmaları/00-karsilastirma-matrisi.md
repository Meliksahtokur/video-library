# Karşılaştırma Matrisi

## Snapshot ve yapısal olgunluk

| Proje | HEAD | Lisans durumu | GitNexus | Test yüzeyi* | Yakınlık |
|---|---|---|---:|---:|---|
| `steipete/summarize` | `be04012` | MIT dosyası | 11.307 node / 300 flow | 621 | çok yüksek, acquisition/policy |
| `youtube-transcriber` | `7a666b4` | AGPL-3.0 | 1.366 / 115 | 2 | çok yüksek, ürün/extension/MCP |
| `SubtideX` | `8738fa4` | MIT dosyası | 301 / 25 | 0 | çok yüksek, browser capture |
| `video-chapters-extension` | `73e6d01` | GPL-3.0+ | 1.274 / 106 | 35 | orta, sade DOM örneği |
| `mcptube` | `e619bc1` | metadata MIT, dosya yok | 1.144 / 85 | 23 | yüksek, knowledge model |
| `BiliSum` | `73eebcb` | MIT dosyası | 5.246 / 300 | 46 | orta, ASR ve local app |
| `youtube-summarizer` | `c6d0303` | lisans bulunamadı | 2.632 / 107 | 39 | orta, playlist/batch UX |
| `youtube-transcript-api` | `72d7971` | MIT dosyası | 381 / 9 | 21 | çekirdek dependency |
| `yt-dlp` | `aefce1e` | Unlicense | 16.729 / 300 | 93 | çekirdek adapter/tool |

`*` Dosya adı/dizin desenine göre yaklaşık test dosyası sayısıdır; testlerin
canlılığı veya kapsama yüzdesi değildir. 300 flow GitNexus üst sınırıdır.

## Capability matrisi

| Proje | Direct caption | Browser | Playlist | Queue | Kalıcı library | LLM/taksonomi | MCP | ASR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| summarize | evet | evet | sınırlı | hayır | cache | özet | hayır | çoklu |
| youtube-transcriber | evet + yt-dlp | evet | hayır | UI queue | SQLite | serbest özet | evet | local/cloud |
| SubtideX | evet + DOM | evet | hayır | hayır | export | hayır | hayır | hayır |
| video-chapters-extension | DOM | evet | hayır | hayır | session | chapter | hayır | hayır |
| mcptube | yt-dlp | hayır | roadmap | hayır | SQLite/wiki | tek geçiş | evet | hayır |
| BiliSum | YouTube'da hayır | hayır | hayır | task store | SQLite/files | özet/RAG | hayır | güçlü |
| youtube-summarizer | YTA | hayır | resmi API | thread queue | JSON cache | özet | hayır | hayır |
| youtube-transcript-api | evet | hayır | hayır | hayır | hayır | hayır | hayır | hayır |
| yt-dlp | evet | hayır | evet | hayır | archive/file | hayır | hayır | audio çıkarır |

## Benimseme kararı

| Kaynak | Karar | Gerekçe |
|---|---|---|
| youtube-transcript-api | doğrudan dependency | dar, MIT, timestamp/manual-auto modeli |
| yt-dlp | doğrudan executable/package adapter | playlist + subtitle çeşitliliği, izolasyon gerekli |
| summarize | desenleri uyarla; opsiyonel dış adapter düşünülebilir | en olgun fallback/cache/diagnostics, fakat Node 24 ve geniş ürün |
| SubtideX | browser companion için seçici MIT reuse mümkün | panel + InnerTube + PO-token-aware fallback |
| youtube-transcriber | yalnız tasarım ilhamı | ürünümüze en yakın, fakat AGPL ve düşük test yüzeyi |
| mcptube | knowledge/tek-call deseni | taxonomy governance ve Postgres'i kendimiz kuracağız |
| BiliSum | yalnız ASR exception path deseni | YouTube için her zaman audio/ASR pahalı |
| video-chapters-extension | DOM ve domain model ilhamı | GPL nedeniyle kod reuse yok |
| youtube-summarizer | UX/test senaryosu ilhamı | lisans yok, eski YTA API, in-memory/thread ağırlığı |

## Ürün-ölçeği muadiller (2026-07-16 eki, web temelli ön inceleme)

Aşağıdaki projeler ilk taramada atlanmıştı; kaynak kod klonu + GitNexus
yapılmadı, README/resmi docs düzeyinde incelendi. Lisanslar `LICENSE`
dosyasından doğrulandı. Kod düzeyi iddialar reuse öncesi kaynakta
doğrulanmalıdır.

| Proje | Aktivite | Lisans | Yakınlık | Karar |
|---|---|---|---|---|
| [`tldw_server`](12-tldw-server.md) | aktif, 0.1.40 Beta, ~13.8k commit | GPL-3.0 | **en yakın ürün rakibi**: playlist ingest + transcribe + özet + RAG | önce ürün olarak dene; ADR-0005 kapısı; kod reuse yok |
| [`yt-fts`](13-yt-fts.md) | terk edilmiş | Unlicense | Faz 5 arama katmanının yalın kanıtı | desen + seçici kod reuse serbest |
| [`Karakeep`](14-karakeep.md) | aktif, v0.32.x | AGPL-3.0 | komşu ürün: bookmark + serbest AI tag | yalnız UX ilhamı; kod reuse yok |
| [`TubeArchivist`](15-tubearchivist.md) | aktif, ~8.3k yıldız | GPL-3.0 | komşu ürün: download-first arşiv | subscription/scheduler ürün deseni; mimari anti-örnek |

Bu ek, ilk 9 raporun hükmünü değiştirmez; fakat Gate 0'ın "muadil projeler
karşılaştırıldı" maddesi ancak tldw_server fiilen denenip sonucu ADR-0005'e
işlendiğinde tam kapanmış sayılır.

## En önemli kaynak kod gerçekleri

1. `summarize`, caption bulamayınca `yt-dlp` ile subtitle değil audio indirip ASR
   yapıyor; bizim fallback'imiz subtitle-only kalmalı.
2. `youtube-transcriber`, page scrape ile `yt-dlp` subtitle-only yöntemini
   `Promise.any` ile yarıştırıyor; hız sağlar ama aynı video için çift upstream
   yük yaratır. Biz seri, sınıflandırılmış fallback kullanmalıyız.
3. BiliSum bu committe yalnız Bilibili için subtitle-first; YouTube doğrudan
   audio download + ASR yoluna gider.
4. mcptube README ile kaynak driftlidir: README `youtube-transcript-api` derken
   `vision` branch kaynak kodu transcripti `yt-dlp` info dict'inden alır.
5. `yt-dlp` varsayılan olarak tek tercih edilen subtitle dili seçer; açık
   `subtitleslangs` verilirse birden fazla dil alabilir. `-N 1` subtitle limiti
   değil medya fragment concurrency'sidir.
