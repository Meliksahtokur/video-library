# Minimum Veri Modeli

## Tablolar

### `playlists`

YouTube playlist kimliği, başlık, aktiflik, son sync cursor/zamanı ve kaynak
ayarları. `source_type` (`playlist | channel | link_list`) kaynak türünü
ayırır; kanal kaynağı uploads playlist'i (`UU...`) olarak bu tabloya normalize
edilir, ayrı kanal tablosu yoktur. Secret/cookie saklamaz.

### `videos`

`youtube_video_id` unique; başlık, kanal, yayın zamanı, süre, erişilebilirlik ve
işleme durumu. Playlistten bağımsız kanonik video kaydıdır.

### `playlist_videos`

Many-to-many üyelik. `(playlist_id, video_id)` unique; `position`, ilk/son
görülme zamanı ve `present | removed` durumu taşır. Silinen membership geçmişi
korunur.

### `transcripts`

Video, provider, dil, manual/generated, segment JSON veya normalize child
segmentleri, transcript hash, provider metadata ve alınma zamanı. Aynı anlamlı
transcript tekrar enrichment başlatmamalıdır.

### `artifacts`

Özet, sınıflandırma ve ileride chunk özetlerini saklar. Zorunlu provenance:
`artifact_type`, `input_hash`, `model`, `provider`, `prompt_version`,
`schema_version`, `taxonomy_version`, çıktı JSON, token/maliyet ve timestamps.

### `taxonomy_nodes`

Eksen, değişmez ID, parent, slug, ad, açıklama, aktiflik ve sürüm bilgisi.

### `video_taxonomy`

Video-artifact-node ilişkisi, güven ve evidence timestamp'leri. Aynı artifact ve
node için duplicate oluşmaz.

### `taxonomy_proposals`

LLM'in doğrudan kategori açmadan bıraktığı toplu review kuyruğu.

### `jobs`

`job_type`, subject, state, attempt, max attempts, `retry_at`, lease owner/expiry,
input hash, hata sınıfı ve bounded hata özeti. İş sonucu ile state geçişi aynı
transaction sınırında kapanır.

### `sync_runs`

Playlist taramasının başlangıç/bitiş zamanı; görülen, eklenen, kaldırılan video
sayıları; cursor ve sınıflandırılmış hata özeti.

### İleride `chunks`

Full-text/vector arama değer kanıtladıktan sonra eklenir. Başlangıçta transcript
ve artifact JSON üstünden basit arama yeterlidir.

## Önemli constraint'ler

```text
videos                  UNIQUE (youtube_video_id)
playlist_videos         UNIQUE (playlist_id, video_id)
transcripts             UNIQUE (video_id, provider, language, transcript_hash)
artifacts               UNIQUE (video_id, artifact_type, input_hash,
                                prompt_version, taxonomy_version)
video_taxonomy          UNIQUE (artifact_id, taxonomy_node_id)
taxonomy_proposals      UNIQUE (taxonomy_version, axis, parent_id,
                                normalized_name)
```

Aktif job uniqueness partial index veya ayrı dedup key ile uygulanır. Çok worker
ihtiyacı doğarsa correctness kod içi "önce var mı?" kontrolünden değil Postgres
constraint ve transaction'larından gelmelidir.
