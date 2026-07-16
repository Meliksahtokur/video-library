# youtube-transcript-api

- URL: https://github.com/jdepoix/youtube-transcript-api
- Branch/HEAD: `master` / `72d79711ec4db95262660029b4d63298b0820502`
- İncelenen commit tarihi: 2026-05-13
- Lisans: MIT (`LICENSE` mevcut)
- Stack: Python library/CLI, requests
- GitNexus: 381 node, 679 edge, 22 cluster, 9 flow
- Yaklaşık test dosyası: 21; 1 CI workflow

## Gerçek fetch flow

```text
YouTubeTranscriptApi.list/fetch
    -> GET watch HTML
    -> HTML'den INNERTUBE_API_KEY
    -> POST youtubei/v1/player
    -> captionTracks listesi
    -> seçilen baseUrl GET
    -> XML parse -> FetchedTranscriptSnippet
```

Kanıt:

- `youtube_transcript_api/_api.py::YouTubeTranscriptApi`
- `_transcripts.py::TranscriptListFetcher._fetch_captions_json`
- `_transcripts.py::Transcript.fetch`
- `_transcripts.py::_TranscriptParser`
- `_errors.py`
- `proxies.py`

## Güçlü yanlar

- Dar ve doğrudan transcript problemi.
- Manual/generated ayrımı ve dil önceliği.
- Timestamp + duration segment modeli.
- Translation track desteği.
- Disabled, unavailable, blocked, rate-limit, age restriction, PO token ve
  parse hataları için zengin exception taksonomisi.
- HTTP session/proxy dependency injection.
- Headless browser ve resmi API key gerektirmemesi.

## Sınırlar

- Undocumented YouTube web-client API'sine bağlı.
- Cloud IP ve yüksek istek hacminde block riski.
- `&exp=xpe` caption URL'lerinde `PoTokenRequired`.
- Cookie authentication README'ye göre geçici olarak çalışmıyor.
- Playlist/channel discovery yok.
- Dahili retry esasen proxy config/block senaryosuna odaklı; uygulama policy'si
  ayrıca gerekir.

## Doğrudan kullanım kararı

Evet: pinned dependency ve dar adapter arkasında kullanılmalıdır. Domain kodu
library exception'larını doğrudan taşımaz; ortak error taxonomy'ye çevirir.

Adapter şunları eklemelidir:

- timeout ve response-size policy;
- provider/version ve attempt metrics;
- language/manual-auto selection config;
- normalized hash;
- circuit breaker;
- live contract testleri ayrı marker altında.

## 10.000 video notu

Library'nin birden çok video ID kabul eden CLI'sı batch storage/queue anlamına
gelmez. Concurrency ve checkpoint bizim Postgres job katmanımızda olmalıdır.
Local/home IP üzerinde önce `1`, sonra ölçülmüş `2` concurrency; block oranı
artarsa agresif retry değil circuit breaker uygulanır.

## Hüküm

İlk direct provider adayı; spike sonucu primary veya secondary olacaktır.
