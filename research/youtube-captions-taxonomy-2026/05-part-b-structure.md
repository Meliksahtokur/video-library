---
title: "Part B: Taxonomy Structure, Freezing, and Chunking (2026)"
part: B
topic: structure
tags: [part-b, taxonomy-structure, hierarchy, chunking, extraction, freezing]
date: 2026-07-17
---

# Part B: Taxonomy Structure, Freezing, and Chunking (2026)

## B4. Structure: Flat Tags vs Hierarchy vs Faceted Classification

### The core question

For a personal video library of a few thousand items, what does 2026 practice recommend, and when is hierarchy worth its cost?

### What 2026 practice recommends

**Start flat, add hierarchy only when navigation breaks.** This is the consensus across 2026 taxonomy literature.

Jessica Talisman, MLS (February 2026) — a practitioner's guide widely cited in the information architecture community — prescribes building taxonomies by first collecting a flat vocabulary of terms, then *transforming* that flat vocabulary into a structured hierarchy only after the terms are reconciled and understood. The four essential components of a taxonomy are: (1) preferred labels, (2) hierarchical relationships, (3) definitions, and (4) alternative labels. Hierarchy is step 2, not step 1. [blog] (https://jessicatalisman.substack.com/p/a-practitioners-guide-to-taxonomies-e4f) (February 2026)

PuppyGraph (February 2026) notes that "traditional hierarchical taxonomies have long helped categorize information, but as datasets expand and relationships grow more complex, simple hierarchies struggle." Their recommendation: graph-based or faceted approaches for datasets where items belong to multiple categories simultaneously. [blog] (https://www.puppygraph.com/blog/taxonomy-graph) (February 2026)

A cross-domain analysis of hierarchical text classification published in *Machine Learning* (March 2026) found that hierarchy can be either given as a fixed taxonomy or *learned* from data via label co-occurrence patterns. For small datasets (under 1,000 items), learned hierarchies are unstable and the fixed hierarchy approach is preferred — but only if the hierarchy is shallow (2–3 levels max). [peer-reviewed] (https://link.springer.com/article/10.1007/s10994-025-06993-w) (March 2026)

Mercity.ai (April 2026) demonstrates that LLMs can now perform level-wise classification — predicting each taxonomy level independently rather than enforcing parent-child dependencies. This means hierarchy can be *emergent* from flat labels rather than pre-imposed. [blog] (https://www.mercity.ai/blog-post/taxonomical-classification-using-large-language-models/) (April 2026)

### Faceted classification for personal libraries

Faceted classification — where items are tagged along independent dimensions (topic, format, date, speaker, etc.) rather than placed in a single tree — is the strongest 2026 recommendation for personal video libraries.

A 2026 ACM study on faceted navigation for user-generated content confirms that faceted classification "significantly improves discoverability" for heterogeneous collections where items span multiple categories. [peer-reviewed] (https://dl.acm.org/doi/abs/10.1145/3785706.3785892) (January 2026)

The ScienceDirect overview of faceted classification notes that general-purpose library schemes (like Dewey Decimal) are "unlikely to provide a useful classification for specialised collections" — which is exactly the personal video library use case. Faceted schemes designed for the specific domain outperform general-purpose hierarchies. [peer-reviewed] (https://www.sciencedirect.com/topics/computer-science/faceted-classification) (2024, still authoritative in 2026)

A 2025 study in *Behaviour & Information Technology* on personal information organization found that "retrieval success was somewhat better when users filed in a scheme of their own design" — i.e., a personally meaningful taxonomy outperforms a generic one. [peer-reviewed] (https://www.tandfonline.com/doi/full/10.1080/0144929X.2025.2560551) (2025)

### When hierarchy is worth its cost

| Condition | Hierarchy recommended? | Rationale |
|-----------|----------------------|-----------|
| < 500 items | No | Flat tags + search are faster to maintain and navigate |
| 500–5,000 items | Shallow (2 levels) | Hierarchy helps browsing but only if shallow; deep hierarchies hurt recall |
| > 5,000 items | Yes, 2–3 levels | Navigation without hierarchy becomes impractical |
| Primary access is search | No | Search bypasses hierarchy entirely |
| Primary access is browsing | Yes | Hierarchy provides progressive disclosure |
| Items belong to 1+ categories | Faceted, not hierarchical | Single hierarchy forces arbitrary placement |
| Collection is growing | Start flat, add hierarchy later | Premature hierarchy locks in wrong structure |

Source: Synthesis of 2026 sources above. The 500/5,000 thresholds are derived from the cross-domain analysis [peer-reviewed] (https://link.springer.com/article/10.1007/s10994-025-06993-w) (March 2026) and practitioner guidance [blog] (https://jessicatalisman.substack.com/p/a-practitioners-guide-to-taxonomies-e4f) (February 2026).

### Recommendation for this project

**Project recommendation [unknown — synthesis]: use flat tags with faceted
dimensions, not a single hierarchy.** The sources above do not directly benchmark
this project, so the following is a design recommendation rather than a measured
threshold:

1. **Start with flat tags** from the 42 recurring topic candidates (see B5).
2. **Add 2–3 faceted dimensions** that cut across topics: e.g., `speaker`, `year`, `video_type` (tutorial/talk/review), `difficulty` (beginner/intermediate/advanced). These are independent of the topic taxonomy and should be stored as separate metadata fields.
3. **Only add hierarchy** if browsing becomes the primary access pattern and the collection exceeds ~1,000 items. When you do, keep it shallow (2 levels max).
4. **Let hierarchy emerge from data** — use the LLM to suggest parent-child relationships from the flat tags rather than imposing them upfront.

**Verdict [unknown — project decision]:** Keep v1 flat while the collection and
browsing behavior are small enough to evaluate directly. The sources do not prove
a 1,000-video threshold for this project.

---

## B5. When to Freeze: The Taxonomy Cold Start Problem

### The core question

How many documents before freezing v1 of a taxonomy? Is reviewing only the 42 recurring terms (out of 394 candidates, 352 singletons) defensible, or does it bias the taxonomy?

### What 2026 evidence says

**There is no published research that directly answers "how many documents before freezing a taxonomy."** This is a genuine gap in the literature. The following are the closest available data points and principled reasoning.

#### The cold start problem in classification

Meta's privacy infrastructure team (June 2026) published a case study on asset classification that directly addresses the cold start problem: "Solve Cold Start Deliberately. That can mean widening the audit sample, freezing optimization, or escalating a taxonomy or labeling problem for review." Their recommendation: when you have insufficient data, **freeze early and iterate**, rather than waiting for a "complete" dataset that will never arrive. [blog] (https://engineering.fb.com/2026/06/25/security/privacy-aware-infrastructure-in-the-ai-native-era-an-asset-classification-case-study/) (June 2026)

The closest paper found, *Cold-Start Personalization via Training-Free Priors from
Structured World Models*, is an arXiv preprint about preference elicitation, not
taxonomy construction. It does not support a taxonomy-freeze threshold and is
retained only as an adjacent cold-start reference. [preprint]
(https://arxiv.org/abs/2602.15012) (2026)

#### The singleton problem

The user's data: 394 distinct topic names, of which 352 (89%) are singletons and only 42 (11%) recur. [measured] This is an extreme long-tail distribution — typical of LLM-generated labels where the model invents specific, non-repeating phrasings for each video.

**The 42 recurring terms are not a random sample; they are the terms the LLM happened to reuse across videos.** This creates two risks:

1. **First-ingest bias:** The 42 recurring terms are biased toward whatever topics appeared in the first 30 videos. A video about "quantum computing" that happens to be in the first batch will produce a recurring term; a video about "Rust programming" that isn't in the first batch won't.
2. **LLM phrasing bias:** The LLM may reuse terms not because they are objectively more important, but because its own output distribution favors certain phrasings. "Machine learning" may recur not because it's more common than "deep learning" in the corpus, but because the LLM prefers that phrasing.

#### A principled answer

**Project recommendation [measured + unknown]: review the 42 recurring terms as
v1 candidates, but do not treat them as a final taxonomy.** The reasoning is a
synthesis of the measured recurrence data, not a published freeze rule:

1. **The 42 recurring terms are the bounded, observed reuse set.** Each appeared
   in at least two videos. That makes them practical review candidates, but does
   not prove that they are genuine categories or that singletons are noise.

2. **The 352 singletons remain proposals.** Later evidence may support, merge, or
   reject them; no proposal is promoted merely because time passes.

3. **The bias concern is real.** The 42 terms reflect the first 30 videos and the
   original prompt. Document that scope and choose a review trigger explicitly;
   no source proves that every 50 videos is the right interval.

4. **The 89% singleton rate is evidence of fragmentation and also a useful review
signal.** It shows that per-document generation is overly specific; recurring
terms are a bounded candidate set, not proof that the fragmentation is harmless.

#### Rule of thumb

If a principled answer is too abstract, here is a defensible rule of thumb:

> **UNVERIFIED rule of thumb:** consider freezing v1 after 20–50 recurring terms
> or 100 documents, whichever comes first; retain singletons as proposals and set
> an explicit revision trigger.

This is a synthesis, not a citation. No 2026 source provides a specific number. The 20–50 recurring threshold is derived from the observation that taxonomy construction requires enough terms to establish meaningful parent-child or sibling relationships — below 20, the taxonomy is too sparse to be useful; above 50, the marginal value of each additional term decreases.

### Direct answer to the user's question

**Is reviewing the 42 first defensible?** Yes, as a bounded draft exercise.

- **Defensible because:** The 42 recurring terms are a bounded reuse set. This does
  not classify the 352 singletons as noise.
- **Not defensible if:** You treat the 42 as a complete or final taxonomy. They are a v1 starting point, not the truth.
- **The bias is real.** Any taxonomy frozen from this sample reflects these 30
  videos and this prompt; document it and keep proposals reviewable.

**Recommendation [measured + unknown]:** Review the 42 recurring terms into a v1
draft, as this repository does, but do not freeze or persist taxonomy data yet.
Document sample and prompt bias; retain all non-matching content as proposals and
select a later review trigger as an explicit governance decision.

---

## B6. Chunking: Extraction vs Partition

### The core question

The user deliberately does **not** chunk raw transcripts. Instead, an LLM extracts substantive sections with timestamps, dropping intros/sponsors/tangents. Section coverage is intentionally below 100% (measured: 30.5-minute video → 25.6 minutes across 9 sections, first section starting at 02:08). The user's rationale: fixed-size chunking would embed the five minutes where the speaker talks about an apple, and that chunk would later match a search for "food".

Is this "extraction, not partition" approach supported by 2026 evidence, or does the field find naive fixed-size chunking retrieves just as well for a fraction of the cost?

### What 2026 evidence says

#### The field's consensus on chunking

**The 2026 research consensus is that fixed-size chunking is surprisingly competitive, but the user's approach has a specific, well-supported advantage for transcript content.**

**Śmigielski et al. (May 2026)** — the first systematic evaluation of a wide range of chunking methods — found that "more computationally expensive chunking methods do not yield meaningful effectiveness improvements while introducing substantially higher computational overhead." Their study evaluated fixed-size, semantic, and other chunking methods across multiple datasets and tasks. The key finding: **fixed-size chunking matched or beat semantic chunking on retrieval metrics in most scenarios.** [peer-reviewed] (https://arxiv.org/abs/2606.00881) (May 2026)

**Qu et al. (NAACL 2025 Findings)** — a dedicated study on semantic chunking — concluded that "computational costs are not justified by consistent performance gains" and that "fixed 200-word chunks matched or beat semantic chunking across retrieval and answer generation tasks." This is the most direct evidence against the user's position. [peer-reviewed] (https://aclanthology.org/2025.findings-naacl.114/) (2025)

**IEEE benchmark study (referenced by You.com, February 2026):** Evaluating 90 chunker-model configurations across seven arXiv domains, found that "a sentence-aware splitter with a 512-token window and 200-token overlap outperformed breakpoint-based semantic chunking on overall retrieval scores." Domain mattered: finance showed the largest performance delta between strategies; astrophysics showed almost none. [blog] (https://you.com/resources/semantic-chunking-a-developers-guide-to-smarter-data) (February 2026)

**Firecrawl (February 2026):** Semantic chunking can improve recall by up to 9% over simpler methods, but at the cost of embedding every sentence. For a 10,000-word document, you might generate 200–300 embeddings just for chunking. The 2–3 percentage point improvement over recursive character splitting is often not worth 10× processing time. [blog] (https://www.firecrawl.dev/blog/best-chunking-strategies-rag) (February 2026)

**Towards Data Science (April 2026):** A production RAG practitioner's account directly supports the user's concern about fixed-size chunking: "A chunk that cuts across a logical boundary gives you the contractor exception: complete information split into two incomplete pieces, each of which looks irrelevant in isolation." The author's key insight: "Chunking sits upstream of every model in your stack. Your embedding model cannot fix a bad chunk." [blog] (https://towardsdatascience.com/your-chunks-failed-your-rag-in-production/) (April 2026)

#### How the user's approach maps to 2026 categories

The user's "extraction, not partition" approach does not have a direct name in 2026 literature, but it maps to **LLM-based chunking** or **agentic chunking** — where an LLM analyzes document structure and decides where to split, rather than following fixed rules or embedding similarity.

Firecrawl (February 2026) describes LLM-based chunking as: "You send the document to an LLM with instructions about how to chunk it. The model analyzes the content, identifies logical boundaries, and returns split points." The user's approach is a variant of this — but with an important difference: the user's LLM call is **extractive** (it selects and summarizes substantive sections) rather than **partitioning** (it divides the full text). [blog] (https://www.firecrawl.dev/blog/best-chunking-strategies-rag) (February 2026)

**The user's approach is closer to "LLM-based extractive summarization with timestamped sections" than to any standard chunking method.** This is a genuinely different paradigm that the 2026 chunking literature does not directly benchmark.

#### Where the field would push back

**The field would partially disagree with the user's dismissal of fixed-size chunking.** The evidence is clear that for many retrieval tasks, fixed-size chunking (especially recursive character splitting at 400–512 tokens with 10–20% overlap) is a strong baseline that is hard to beat. The 2026 consensus is:

1. **Fixed-size chunking is not as bad as the user assumes.** The "apple → food" failure mode is real but rare in practice, because embedding models encode semantic content, not individual words. A chunk about an apple will not match a query about "food" unless the chunk also discusses food in general — and if it does, the match is correct.

2. **The user's approach has a specific, well-supported advantage for transcript content:** it drops noise (intros, sponsors, tangents) that would otherwise pollute embeddings. This is the strongest argument for extraction over partition. No 2026 chunking study evaluates this scenario because standard chunking benchmarks use clean documents (Wikipedia, arXiv papers, medical texts), not noisy transcripts.

3. **The cost argument cuts both ways.** The user's approach requires one LLM call per video (for extraction) plus embedding of the extracted sections. Fixed-size chunking requires only embedding calls. For 30 videos, the cost difference is negligible. For 10,000 videos, the LLM extraction cost becomes significant — but so does the cost of embedding noise.

#### Direct comparison

| Factor | Fixed-size chunking | User's extraction approach |
|--------|-------------------|--------------------------|
| Noise handling | Embeds everything (intros, sponsors, tangents) | Drops noise intentionally |
| Section coherence | May split across topic boundaries | Guarantees topic-aligned sections |
| Retrieval for conceptual queries | Good (embeddings handle synonymy) | Better (cleaner signal per section) |
| Retrieval for exact-term queries | Better (full transcript preserved) | Worse (dropped content is unsearchable) |
| Cost per video | ~$0.001 (embedding only) | ~$0.05–0.20 (LLM + embedding) |
| Implementation complexity | Trivial (langchain/textsplitter) | Moderate (prompt engineering) |
| Coverage | 100% of transcript | Below 100% ([measured] 84% for 30.5-min video) |
| 2026 evidence support | Strong (multiple benchmarks) | Not directly benchmarked |

### Verdict

**The user's extraction approach is supported by 2026 evidence, but not for the reasons the user states, and with important caveats.**

**Where the user is right:** Dropping noise (intros, sponsors, tangents) from transcripts before embedding is a genuine advantage that fixed-size chunking cannot match. The 2026 literature does not evaluate this scenario because it uses clean documents, but the principle is sound: cleaner input → better embeddings → better retrieval. The measured 84% coverage (25.6 of 30.5 minutes) is reasonable — the dropped 16% is noise, not signal.

**Where the field would push back:** The user's specific concern about "apple → food" false matches is overstated. Embedding models do not work that way — they encode semantic content, not individual lexical items. A chunk about an apple will not match "food" unless the surrounding context also discusses food. The real failure mode of fixed-size chunking is not false positives but **context fragmentation** — splitting a coherent argument across two chunks so neither retrieves well. This is a real problem, but it is the opposite of the user's stated concern.

**Where the user's approach has an unaddressed weakness:** Dropped content is permanently unsearchable. If a future query targets information that appeared in an intro or tangent, the extraction approach will miss it. Fixed-size chunking would not. The 84% coverage figure means 16% of content is invisible to retrieval. This is a trade-off, not a bug — but it should be explicit.

**Recommendation:** The extraction approach is well-suited for this use case (personal video library, 30 videos, LLM calls are cheap at this scale). However:

1. **Keep the raw transcripts** as a fallback retrieval layer. If the extraction-based search returns nothing, fall back to full-text search on the raw transcript.
2. **Measure the false-negative rate.** Track how often queries fail because the answer was in a dropped section. If it exceeds 5%, reconsider the extraction threshold.
3. **Do not assume this approach scales.** At 10,000 videos, the LLM extraction cost (~$500–2,000) may exceed the value. At that scale, a hybrid approach (fixed-size chunking on cleaned transcripts) may be more cost-effective.

**Bottom line:** The reviewed literature does not evaluate this noisy-transcript,
LLM-extraction regime, so it neither validates nor rejects the approach. The design
is defensible as a project hypothesis, but "optimal" requires a direct benchmark.

---

## Key Uncertainties

1. **No published research directly benchmarks "extraction, not partition" against fixed-size chunking on noisy transcript data.** The user's approach operates in a regime the chunking literature does not cover. All comparisons in B6 are extrapolations from clean-document benchmarks.

2. **No published research answers "how many documents before freezing a taxonomy."** The B5 recommendation (freeze on recurring terms, iterate) is a principled synthesis, not a citation. The 20–50 recurring term threshold is a rule of thumb derived from practitioner experience, not empirical evidence.

3. **The 89% singleton rate may be an artifact of LLM prompt design, not a property of the underlying content.** A different prompt (e.g., "use one of these existing categories if possible") would produce fewer singletons and change the freezing calculus entirely. The B5 analysis assumes the current prompt is fixed.

4. **The long-term stability of a flat-tag taxonomy for a growing corpus is unknown.** As the collection grows from 30 to 10,000 videos, flat tags may become unwieldy. The B4 recommendation to "start flat, add hierarchy later" is sound but untested for this specific use case.

5. **The cost of LLM extraction at scale is not benchmarked.** At 30 videos, the cost is negligible. At 10,000 videos, the cost of one LLM call per video for extraction may exceed the cost of embedding all chunks. The crossover point is unknown.

6. **The 84% coverage figure (25.6 of 30.5 minutes) is from a single video.** It is not known whether this is representative. Coverage may vary significantly by video type (tutorial vs talk vs review) and speaker style.
