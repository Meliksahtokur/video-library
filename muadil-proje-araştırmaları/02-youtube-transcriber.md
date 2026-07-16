# lifesized/youtube-transcriber

- URL: https://github.com/lifesized/youtube-transcriber
- Branch/HEAD: `main` / `7a666b47ff9f296cc67e1e2ae2357f0177c5c13a`
- İncelenen commit tarihi: 2026-06-12
- Lisans: AGPL-3.0 (`LICENSE` mevcut)
- Stack: Next.js, TypeScript, Prisma/SQLite, Chrome extension, MCP server
- GitNexus: 1.366 node, 2.916 edge, 65 cluster, 115 flow
- Yaklaşık test dosyası: 2; CI workflow bulunamadı

## Neden en yakın ürün?

Transcript alma, local library, duplicate detection, queue UX, browser
extension ve MCP yüzeyini tek üründe birleştiriyor. Bizim taksonomi/playlist
membership/Postgres katmanımız eksik olsa da ürün akışı çok yakındır.

## Gerçek transcript flow

```text
POST /api/transcripts
    -> normalize platform/video_id
    -> SQLite unique videoId duplicate lookup
    -> client segments geldiyse fast path save
    -> aksi halde fetchTranscript
         -> WEB page scrape ---------+
         -> yt-dlp subtitle-only ----+--> Promise.any, fastest wins
         -> optional Innertube clients
         -> hepsi başarısızsa audio + local/cloud Whisper
    -> save transcript JSON
```

Kaynak kanıtı:

- `app/api/transcripts/route.ts::POST`
- `lib/transcript.ts::fetchTranscript`
- `lib/transcript.ts::fetchTranscriptWebFallback`
- `lib/transcript.ts::fetchSubtitlesViaYtdlp`
- `lib/transcript.ts::transcribeAudioFallback`
- `prisma/schema.prisma::Video`

## Çok değerli desenler

- Extension panel-scrape segmentlerini server'a gönderirse caption/ASR'ı
  tamamen atlayan fast path.
- Extension local/cloud mode ve kuyruk UX'i.
- Caption XML ile VTT parser'ını aynı canonical `startMs/durationMs` modeline
  çevirme.
- Auto-caption rolling overlap temizliği.
- Metadata fetch ile transcript fetch'i paralel yürütme.
- MCP'de `transcribe`, `list_transcripts`, `search_transcripts`,
  `get_transcript` ve progress notification yüzeyi.
- Local servis yoksa anlaşılır MCP hata mesajı.

## Kritik problemler

- AGPL kodunu kopyalamak/uyarlamak dağıtılan ağ servisinde güçlü copyleft
  yükümlülüğü doğurabilir. Biz varsayılan olarak kod kopyalamayacağız.
- Caption page scrape ile yt-dlp'yi her videoda `Promise.any` ile yarıştırmak
  aynı video için çift upstream yük oluşturur; 10.000 videoda kötü policy.
- Queue esasen browser/UI session kuyruğu; durable Postgres lease değildir.
- SQLite `videoId` duplicate'i var fakat playlist membership, transcript
  version/hash ve artifact provenance yok.
- Provider config API key'leri SQLite'ta düz string alanlar olarak saklanıyor.
- Test/CI yüzeyi ürün kapsamına göre çok küçük.

## Doğrudan kullanılabilir mi?

MCP/local app olarak ayrı süreç halinde çalıştırmak teknik olarak mümkün, fakat
ürünümüzün kanonik storage ve taxonomy akışını ikiye böler. Direct dependency
veya fork önerilmez.

## Bizim için alınacaklar

- Extension → canonical segment import kontratı.
- Local service discovery/health ve progress UI.
- Browser queue ergonomisi.
- MCP'yi sonradan eklenen ince facade olarak tutmak.
- VTT rolling-caption dedup için test vakaları; implementasyon yeniden yazılır.

## Hüküm

En iyi ürün/UX referansı, ancak AGPL ve düşük test olgunluğu nedeniyle kod
kaynağı değil davranış/spec kaynağı.
