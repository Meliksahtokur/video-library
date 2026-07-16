# tldw_server (Too Long, Didn't Watch)

- URL: https://github.com/rmusser01/tldw_server
- Kaynak: `the-crypt-keeper/tldw` fork'u; ayrıca https://www.tldwproject.com
- İnceleme tarihi: 2026-07-16
- İncelenen sürüm: `main`, release line `0.1.40 Beta`; ~13.788 commit, ~1.4k yıldız
- Lisans: **GPL-3.0** (`LICENSE` dosyası raw fetch ile doğrulandı)
- Stack: Python/FastAPI, Next.js WebUI + Admin UI, in-repo browser extension,
  SQLite varsayılan + "PostgreSQL Content Mode", 16+ LLM provider,
  OpenAI-uyumlu Chat/Audio/Embeddings/Evals endpoint'leri, Whisper (local ASR),
  RAG pipeline, Docker compose profilleri

> **Yöntem farkı:** Bu rapor 01-09 raporlarından farklı olarak kaynak kod
> klonu + GitNexus temelli değildir; README, resmi dokümantasyon ve üçüncü
> taraf inceleme (XDA, 2025-08) üzerinden yapılmış ürün-ölçeği ön incelemedir.
> Kod düzeyi iddialar reuse öncesi kaynak kodda doğrulanmalıdır.

## Ne yapıyor

Kendini "Open Source NotebookLM" ve kişisel araştırma asistanı olarak
konumlandıran, API-first bir medya analiz platformu. Video, ses, doküman,
web sayfası ve PDF ingest eder; YouTube linki, link listesi dosyası veya
**playlist** kabul eder. Transkripsiyon local Whisper ile yapılır; özetleme
için herhangi bir LLM provider (Ollama dahil) seçilebilir. RAG ile kendi medya
kütüphanesi üzerinde sohbet, chunking, prompt araçları, eval karşılaştırması,
TTS ve "Collections (read-it-later)" içerir. Tamamı self-hosted.

## Bizim spec ile örtüşme

| Bizim V1 kapsamı | tldw_server |
|---|---|
| Playlist'ten video keşfi | drop-in playlist ingest var; sürekli sync/watch belirsiz |
| Transcript edinme | var, fakat ağırlıklı yol Whisper ASR (audio indirme) |
| Tek structured LLM özet | özet var; structured taxonomy çıktısı yok |
| Kontrollü taksonomi + proposal | yok; serbest özet/RAG |
| Timestamp evidence + kaynağa dönüş | kısmen (transcript var; evidence kontratı yok) |
| Aranabilir kütüphane | var (FTS + RAG + chat) |
| Restartable batch / job provenance | belirsiz; beta, "rough edges" uyarısı |

Kullanıcıya görünen değerin kabaca %60-70'ini bugün veriyor. Vermedikleri tam
olarak bizim ayırt edici katmanlarımız: transcript-first (medya indirmeden),
taxonomy governance, artifact provenance ve ölçülmüş provider politikası.

## Güçlü yanlar

- Çok geniş, aktif geliştirilen, gerçek kullanıcıları olan bir ürün.
- Provider-bağımsız LLM katmanı ve OpenAI-uyumlu API tasarımı.
- Postgres content mode, multi-user ve AuthNZ üzerinde çalışıyorlar.
- Browser extension repo içinde; bizim companion fikrimizin canlı örneği.

## Zayıf yanlar / bizim için riskler

- Devasa yüzey: evals, TTS, chatbooks, admin UI... Kişisel kütüphane ihtiyacı
  için operasyonel yük yüksek; "Beta, expect rough edges" resmi ifadesi.
- Varsayılan akış ASR-ağırlıklı; bizim "video/audio indirme normal yol
  değildir" ilkemizle çelişir.
- Sınıflandırma serbest; kontrollü eksen/allowlist/proposal kavramı yok.
- GPL-3.0: kod kopyalanırsa türev eser GPL olur; lisans kararımız (D-005)
  verilmeden kod reuse yapılmamalı. Desen/ilham serbest.

## Bizim için alınacaklar

- **Önce ürün olarak dene:** Faz 1 başlamadan Docker single-user profiliyle
  kaldırıp 10 videoluk gerçek deneme yap (ADR-0005 kapısı).
- Provider-bağımsız LLM konfigürasyon deseni ve Docker profil/verify akışı
  (setup → start → verify make hedefleri) portfolio-quality için iyi örnek.
- Chunking + RAG'ı ürünleştirmeden önce FTS ile yaşama kararımızı doğruluyor:
  tldw'nin karmaşıklığının büyük kısmı RAG/chat yüzeyinden geliyor.

## Alınmaması gerekenler

- GPL kod kopyası (lisans kararı öncesi kategorik olarak hayır).
- ASR-first varsayılanı.
- Tek repoda WebUI + admin + eval + TTS monoliti; bizim kapsam disiplinimizin
  anti-örneği.

## Doğrudan kullanılabilir mi?

Evet — ve bu ciddi bir seçenek. "Kütüphaneye sahip olmak" tek amaçsa build
yerine tldw_server kullanmak savunulabilir. Bizim projeyi haklı çıkaran şey
transcript-first politika, taxonomy governance, provenance ve portföy hedefi.
Bu karşılaştırma denemeden değil ölçülerek kapanmalı: bkz. ADR-0005.

## Hüküm

Araştırılan tüm projeler içinde bize ürün olarak en yakın rakip. Fork edilmez,
kodu kopyalanmaz; fakat build kararı ancak bu ürün fiilen denenip
yetersizliği belgelendikten sonra "kanıtlı" sayılır.
