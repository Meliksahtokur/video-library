---
title: "Part B: Retrieval & Embedding Models (2026)"
part: B
topic: retrieval
tags: [part-b, retrieval, pgvector, bm25, embeddings, postgresql, fts]
date: 2026-07-17
---

# Part B: Retrieval & Embedding Models (2026)

## B7. Retrieval Baseline: PostgreSQL FTS/BM25 vs pgvector at Small Scale

### The core question

At a scale of hundreds to ~10,000 documents, is embedding-based retrieval (pgvector) worth the infrastructure over a strong PostgreSQL full-text search (FTS) baseline? The answer depends on what kind of queries you need to support.

### What PostgreSQL FTS gives you out of the box

PostgreSQL's built-in `tsvector`/`tsquery` full-text search provides:

- **Stemming and stop-word removal** — handles morphological variants automatically
- **Ranking via `ts_rank`** — TF-IDF-style relevance scoring
- **GIN indexes** — fast lookups even at millions of rows
- **Zero additional infrastructure** — it ships with every PostgreSQL install

PostgreSQL FTS is *lexical* search: it matches terms. It does not handle synonyms, conceptual similarity, or paraphrasing. A search for "machine learning" will not match "deep neural networks" unless both phrases happen to co-occur in the same document.

### BM25 in PostgreSQL in 2026

As of 2026, true BM25 ranking (with term-frequency saturation and document-length normalization) is available in PostgreSQL through two extensions:

- **pg_textsearch** (Tiger Data / Timescale) — brings BM25-based search to Postgres with term saturation and document-length normalization [official docs] (https://github.com/timescale/pg_textsearch)
- **pg_search** (ParadeDB) — BM25 full-text search as part of the ParadeDB Postgres distribution [official docs] (https://github.com/paradedb/paradedb/tree/main/pg_search)
- **VectorChord-BM25** — claims 3× faster than Elasticsearch for BM25 ranking [blog] (https://blog.vectorchord.ai/vectorchord-bm25-revolutionize-postgresql-search-with-bm25-ranking-3x-faster-than-elasticsearch) (February 2025)

These are newer than pgvector and may not be available on all managed Postgres providers (RDS, Cloud SQL, etc.) without self-hosting.

### What pgvector gives you

pgvector adds a native vector column type to PostgreSQL with:

- **IVFFlat index** — partitions vector space into clusters; lower memory, faster to build, but requires tuning (`lists` and `probes` parameters)
- **HNSW index** — multi-layer graph; better recall, higher memory, slower to build
- **Exact search (no index)** — brute-force kNN; fine for small datasets

Source: [pgvector GitHub] (https://github.com/pgvector/pgvector) [official docs]

### Measured comparisons at small scale

**No published benchmark directly compares PostgreSQL FTS vs pgvector at the 1K–10K document scale.** The following are the closest available data points:

1. **AIMultiple benchmark (April 2026):** On MedRAG-PubMed (medical abstracts), BM25 scored **0.7862 nDCG@3** against `bge-m3` (dense-only) at **0.8038 nDCG@3** — a gap of only **0.018 nDCG@3**, which falls within the 95% confidence interval and is **not statistically significant**. [community report] (https://aimultiple.com/embedding-models) (April 2026)

2. **Qdrant community analysis (March 2026):** Developers who are happy with pgvector typically have datasets under ~1M vectors and do not need metadata filtering or hybrid search. For "a few thousand vectors," pgvector works fine. [vendor claim] (https://qdrant.tech/blog/pgvector-tradeoffs/) (March 2026)

3. **Alex Jacobs production experience (October 2025):** Reports that with no index, pgvector works fine for "a few thousand documents." At a few hundred thousand, searches start taking seconds. At millions, "good luck." [blog] (https://alex-jacobs.com/posts/the-case-against-pgvector/) (October 2025, updated April 2026)

4. **Tiger Data guide (May 2026):** Recommends starting with **exact search** (no index) for small datasets or early validation, then moving to HNSW when latency requires ANN. [blog] (https://www.tigerdata.com/blog/the-postgres-developers-guide-to-vector-index-tradeoffs) (May 2026)

5. **PyImageSearch tutorial (February 2026):** Demonstrates that TF-IDF fails on synonym/paraphrase queries that embeddings handle naturally. "machine learning" → "deep neural networks" is the canonical failure case for lexical search. [blog] (https://pyimagesearch.com/2026/02/09/tf-idf-vs-embeddings-from-keywords-to-semantic-search/) (February 2026)

### Analysis for the YouTube subtitle use case

**At 30–10,000 documents, the practical tradeoffs are:**

| Factor | PostgreSQL FTS | pgvector (exact) | pgvector (HNSW) |
|--------|---------------|-----------------|-----------------|
| Setup | Zero (built-in) | `CREATE EXTENSION vector` | Same + index build |
| Index build time | Benchmark | N/A (no index) | Benchmark |
| Query latency | Benchmark | Benchmark | Benchmark |
| Synonym handling | None | Good | Good |
| Conceptual search | None | Good | Good |
| Exact term match | Excellent | Poor | Poor |
| Infrastructure | Built into PostgreSQL | Extension plus embedding lifecycle | Extension, index, and embedding lifecycle |

**Project inference [unknown]:** Exact pgvector search may be sufficient at 10,000
documents, but no source here measures this workload, dimensionality, hardware,
filtering, or latency. Benchmark before choosing exact search or an HNSW index.

**The real question is not infrastructure cost but retrieval quality.** If your queries are keyword-like ("Python tutorial", "docker compose", "machine learning basics"), PostgreSQL FTS will serve them well. If your queries are conceptual ("videos about functional programming patterns in JavaScript", "talks on distributed systems consistency models"), embeddings will dramatically outperform FTS because they handle synonymy and paraphrase.

### Recommendation

**Deferred recommendation:** Keep PostgreSQL FTS as the baseline. If a later
project benchmark justifies vector retrieval, hybrid search with Reciprocal Rank
Fusion (RRF) is one candidate design:

```sql
WITH keyword_results AS (
  SELECT id, content,
    ts_rank(to_tsvector('english', content), plainto_tsquery('english', 'query')) AS score,
    ROW_NUMBER() OVER (ORDER BY ts_rank(...) DESC) AS rank
  FROM documents
  WHERE to_tsvector('english', content) @@ plainto_tsquery('english', 'query')
  LIMIT 60
),
vector_results AS (
  SELECT id, content,
    1 - (embedding <=> query_embedding) AS score,
    ROW_NUMBER() OVER (ORDER BY embedding <=> query_embedding) AS rank
  FROM documents
  LIMIT 60
)
SELECT id, content,
  COALESCE(1.0 / (60 + k.rank), 0) + COALESCE(1.0 / (60 + v.rank), 0) AS rrf_score
FROM keyword_results k FULL OUTER JOIN vector_results v USING (id)
ORDER BY rrf_score DESC LIMIT 10;
```

This pattern is documented by Tiger Data (May 2026) [official docs] (https://www.tigerdata.com/docs/build/examples/hybrid-search) and is the recommended approach for RAG systems in 2026.

**Verdict:** FTS and vector retrieval are complementary, but pgvector is not
operationally free: embeddings must be generated, stored, migrated when models
change, and tuned. Adopt it only after a project benchmark demonstrates enough
conceptual-retrieval benefit to justify that lifecycle cost. [unknown — project recommendation]

---

## B8. Embedding Models, 2026

### What is best for (a) short topic labels and (b) medium-length section summaries?

#### Short topic labels (1–10 words)

For very short text (topic labels, tags, titles), embedding quality depends heavily on whether the model was trained with a **dense retrieval objective** that handles short queries well.

**Top recommendations (2026):**

| Model | Params | Dims | Type | Cost | Notes |
|-------|--------|------|------|------|-------|
| **voyage-3.5** | Unknown | 1024 | API | $0.060/M tokens | Best Pareto point: 0.9429 nDCG@3 avg across 3 domains [community report] (https://aimultiple.com/embedding-models) (April 2026) |
| **Qwen3-Embedding-8B** | 8B | 2048 | OSS/API | $0.010/M tokens | Strong open-source option [community report] (https://aimultiple.com/embedding-models) (April 2026) |
| **BGE-M3** (dense) | 568M | 1024 | OSS/local | Free | Excellent multilingual; runs on CPU [official docs] (https://huggingface.co/BAAI/bge-m3) |
| **OpenAI text-embedding-3-small** | Unknown | 512–1536 | API | $0.020/M tokens | Reliable baseline, widely supported |
| **pplx-embed-v1-0.6b** | 600M | 1024 | API | $0.004/M tokens | Cheapest viable option [community report] (https://aimultiple.com/embedding-models) (April 2026) |

**For short labels specifically:** The AIMultiple benchmark (April 2026) tested models on retrieval tasks where queries are short (1–3 sentences). voyage-3.5 led with 0.9429 nDCG@3 average across legal, customer support, and healthcare domains. However, the gap between voyage-3.5 and open-source alternatives like Qwen3-8B ($0.010/M) was small enough that for a personal project, the open-source option is likely sufficient. [community report] (https://aimultiple.com/embedding-models) (April 2026)

#### Medium-length section summaries (50–500 words)

For longer text, context window size and long-document handling become important.

**Cheney Zhang benchmark (March 2026):** Tested 10 models on needle-in-a-haystack tasks at 1K–32K character lengths. Results:

| Model | 1K | 4K | 8K | 16K | 32K | Overall |
|-------|----|----|----|-----|-----|---------|
| Gemini Embed 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| OpenAI 3-large | 1.000 | 1.000 | 1.000 | — | — | **1.000** (up to 8K) |
| Jina v4 (3.8B) | 1.000 | 1.000 | 1.000 | — | — | **1.000** (up to 8K) |
| Cohere v4 | 1.000 | 1.000 | 1.000 | — | — | **1.000** (up to 8K) |
| Qwen3-VL-2B | 1.000 | 1.000 | — | — | — | **1.000** (up to 4K) |
| BGE-M3 (568M) | 1.000 | 1.000 | 0.920 | — | — | 0.973 |
| mxbai (335M) | 0.980 | 0.600 | 0.400 | — | — | 0.660 |
| nomic (137M) | 1.000 | 0.460 | 0.440 | — | — | 0.633 |

Source: [blog] (https://zc277584121.github.io/rag/2026/03/20/embedding-models-benchmark-2026.html) (March 2026)

**Key finding for section summaries:** Models under 335M parameters (mxbai, nomic) degrade significantly at 4K characters (~1000 tokens). For section summaries that are typically 50–500 words (well under 4K chars), even lightweight models work fine. But if you ever embed full transcripts (10K+ chars), you need a model with a large context window — Gemini Embed 2 is the only model that scored perfectly across the full 32K range.

#### Local vs API

**Local models that work well for this use case:**

- **BGE-M3** (568M) — runs on CPU, multilingual, 1024-dim, context window ~8K tokens. Slight degradation at 8K (0.920 recall). [official docs] (https://huggingface.co/BAAI/bge-m3)
- **Qwen3-VL-2B** — 2B params, fits on a single 11GB consumer GPU, 2048-dim. Perfect up to 4K chars. [blog] (https://zc277584121.github.io/rag/2026/03/20/embedding-models-benchmark-2026.html) (March 2026)
- **mxbai-embed-large** (335M) — lightweight, English-focused, 1024-dim. Good MRL compression. Degrades past 4K chars. [official docs] (https://huggingface.co/mixedbread-ai/mxbai-embed-large-v1)

**API models worth considering:**

- **voyage-3.5** — best overall quality per dollar at $0.060/M tokens [community report] (https://aimultiple.com/embedding-models) (April 2026)
- **OpenAI text-embedding-3-small** — $0.020/M tokens, reliable, 512–1536 dims
- **Gemini Embedding 2** — best long-document performance, 5 modalities, 3072 dims, but ranked last in MRL compression [blog] (https://zc277584121.github.io/rag/2026/03/20/embedding-models-benchmark-2026.html) (March 2026)

**Recommendation for this project:** Start with **BGE-M3** locally (free, runs on CPU, good multilingual support for YouTube's diverse content). If you need higher quality for conceptual retrieval, add **voyage-3.5** as an API option. The local model handles the 95% case; the API model handles the hard queries.

### Does model choice materially change merge quality, or is the threshold/method the thing that actually matters?

#### What the evidence says

**The threshold/method matters more than the model choice for clustering/merge quality at small scale.**

Evidence:

1. **AIMultiple benchmark (April 2026):** On MedRAG-PubMed, BM25 (0.7862 nDCG@3) was within statistical noise of `bge-m3` dense-only (0.8038 nDCG@3). The 95% confidence intervals overlapped completely — meaning the choice between *any* embedding model and *no* embedding model (BM25) was not significant on this domain. [community report] (https://aimultiple.com/embedding-models) (April 2026)

2. **Same benchmark on CUAD (legal contracts):** The gap between `e5-large-v2` (0.6551) and `openai-3-large` (0.6430) was 0.012 nDCG@3 — also within the confidence interval. The flagship model at 32× the price was not significantly better. [community report] (https://aimultiple.com/embedding-models) (April 2026)

3. **Clinical context study (May 2026):** A study in JMIR Medical Informatics found that "clinical context variables collectively rival model choice" — meaning the specific retrieval context and query formulation mattered as much as which embedding model was used. [peer-reviewed] (https://medinform.jmir.org/2026/1/e94241) (May 2026)

4. **Hybrid TF-IDF and Embedding Model study (June 2026):** A ResearchGate publication found that a hybrid approach using TF-IDF and E5 embeddings "significantly enhances the accuracy" of similarity and clustering — but the improvement came from the *combination method*, not from the embedding model alone. [peer-reviewed] (https://www.researchgate.net/publication/400100584_Hybrid_TF-IDF_and_Embedding_Model_for_Improving_Similarity_and_Clustering_Accuracy) (June 2026)

5. **Cheney Zhang benchmark (March 2026):** The needle-in-a-haystack results show that model *size* (and by extension, context window) is the primary differentiator for long documents. For short text (under 4K chars), all models above 335M parameters performed identically (1.000 recall). [blog] (https://zc277584121.github.io/rag/2026/03/20/embedding-models-benchmark-2026.html) (March 2026)

#### Practical implications for merge quality

For the specific task of **merging topic labels and section summaries** (the user's use case):

- **At 30 videos:** The corpus is cheap enough to compare several models and merge
  methods directly. No cited experiment proves that model choice is irrelevant or
  that different models will cluster these labels similarly. [unknown]

- **At 1,000–10,000 videos:** Model, input length, dimensionality, merge method,
  and threshold may all matter. Their relative effect on this corpus is unknown.

- **Merge method is a separate variable:** Cosine thresholds, hierarchical
  clustering, HDBSCAN, and LLM-assisted merging should be compared independently
  from the embedding model. The cited HERCULES work does not isolate model choice
  from method choice on this project's labels. [preprint]
  (https://arxiv.org/abs/2506.19992)

#### Recommendation

**Recommendation [unknown]:** BGE-M3 is one local candidate, not a settled choice.
Compare it with at least one alternative while tuning the merge method and
threshold on reviewed pairs from this corpus.

---

## Key Uncertainties

1. **No published benchmark directly compares PostgreSQL FTS vs pgvector at the 1K–10K document scale.** All available data points are extrapolations from larger-scale benchmarks or anecdotal community reports. A direct A/B test on the user's own data would be the most reliable guide.

2. **The "model choice vs threshold" question lacks controlled experiments on the specific task of merging topic labels.** The evidence from retrieval benchmarks (where model gaps are small) and clustering studies (where method dominates) is suggestive but not definitive for this exact use case.

3. **BGE-M3's performance on very short text (1–5 word topic labels) is not separately benchmarked** in any of the 2026 sources found. The AIMultiple benchmark uses queries of 1–3 sentences, not single keywords. Short-text embedding quality may differ from sentence-level retrieval quality.

4. **pg_textsearch and pg_search availability on managed PostgreSQL** (RDS, Cloud SQL, Supabase, etc.) is unclear as of July 2026. If the user is on a managed provider, they may not be able to use true BM25 without self-hosting.

5. **The long-term stability of embedding spaces** for a growing corpus is unknown. As new videos are added, previously computed embeddings may need regeneration if the model changes, and the similarity thresholds that worked at 30 videos may not generalize to 10,000.
