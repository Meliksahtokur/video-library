# mcptube

- URL: https://github.com/0xchamin/mcptube
- Branch/HEAD: `vision` / `e619bc1c0ab425ecb7b214819b9f434fdf4809a3`
- İncelenen commit tarihi: 2026-04-13
- Lisans: `pyproject.toml` ve README MIT diyor; klonda `LICENSE` dosyası yok
- Stack: Python 3.12, FastMCP, Typer, yt-dlp, LiteLLM, SQLite/wiki
- GitNexus: 1.144 node, 1.928 edge, 36 cluster, 85 flow
- Yaklaşık test dosyası: 23; CI workflow bulunamadı

## Gerçek kaynak akışı

```text
McpTubeService.add_video
    -> parse video_id
    -> repository.exists
    -> YouTubeExtractor.extract
         -> yt-dlp extract_info(download=False)
         -> subtitle/automatic_captions içinden JSON3 seç
         -> caption URL'yi urlopen ile indir
         -> timestamp segmentlerine parse et
    -> SQLite save
    -> optional LLM classify
    -> optional scene frames + vision
    -> WikiEngine single-pass knowledge extraction/update
```

Kanıt:

- `src/mcptube/ingestion/youtube.py::YouTubeExtractor`
- `src/mcptube/service.py::McpTubeService.add_video`
- `src/mcptube/storage/sqlite.py::SQLiteVideoRepository`
- `src/mcptube/wiki/engine.py::WikiEngine.ingest_video`
- `src/mcptube/wiki/extractor.py::KnowledgeExtractor.extract`

## Doküman drift'i

README `YouTubeExtractor`ın transcript için `youtube-transcript-api`, metadata
için `yt-dlp` kullandığını söylüyor. İncelenen `vision` branch kaynak kodu ise
her ikisini `yt-dlp` info dict üzerinden yapıyor. Ayrıca README `LICENSE`
dosyasına link veriyor, fakat shallow klonda dosya yok. Direct reuse öncesi
upstream lisans/branch durumu doğrulanmalıdır.

## Güçlü yanlar

- Extractor, service, repository ve wiki sınırları temiz.
- Manual subtitle auto-caption'dan önce seçiliyor.
- JSON3, timestamp segment modeline doğrudan çevriliyor.
- Tek LLM çağrısında summary, timestamps, entity, topic ve concept çıkarımı.
- CLI ve MCP ince facade, business logic service katmanında.
- Wiki update farklı videolardaki entity/topic katkılarını biriktiriyor.

## Bizim için alınacaklar

- `TranscriptProvider` adapter sınırı ve JSON3 parser fixture'ları.
- Tek structured LLM çağrısı.
- CLI/MCP'nin aynı application service'i çağırması.
- Entity/topic contribution'da kaynak video + timestamp provenance.

## Alınmaması gerekenler

- `exists()` sonra insert correctness'i; race-safe Postgres constraint değil.
- Her yeni videoda wiki topic/concept'i serbestçe yaratmak. Bizde taxonomy ID
  allowlist + proposal review var.
- İngilizceye sabit `_LANG_PREFERENCE`.
- Caption URL'yi stdlib `urlopen` ile doğrudan çekmek; host/size/redirect policy
  eksik.
- İlk günden scene/vision/vector/wiki katmanlarının tamamı.

## Doğrudan kullanılabilir mi?

MCP server olarak ayrı ürün kullanılabilir, fakat bizim playlist membership,
job, taxonomy ve artifact modelimizi karşılamaz. Fork/dependency yerine mimari
desen kaynağıdır. Lisans dosyası açıklığa kavuşmadan kod kopyalanmaz.

## Hüküm

En iyi single-pass knowledge extraction referansı. Acquisition ve storage
uygulaması production ölçeği için yeterli değil.
