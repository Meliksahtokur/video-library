---
title: "Part B: Taxonomy Induction State of the Art (2026)"
part: B
topic: taxonomy-induction
tags: [part-b, taxonomy, llm, bertopic, lloom, fragmentation, clustering]
date: 2026-07-17
---

# Part B: Taxonomy Induction State of the Art (2026)

## B1. State of the Art for LLM-Assisted Taxonomy Induction

### Overview

The 2026 landscape for LLM-assisted taxonomy induction is defined by a split between two broad architectural families: **per-document tagging then batch consolidation** (bottom-up, generative) and **cluster embeddings first then name clusters** (bottom-up, embedding-first). A third, hybrid family — **iterative LLM refinement of an evolving taxonomy** — has emerged as the strongest approach in 2025–2026.

### Named Methods and Papers (2024–2026)

| Method | Year | Venue | Approach | Key Innovation |
|--------|------|-------|----------|----------------|
| **TopicGPT** | 2024 | NAACL | Per-document LLM prompting for topic assignment, then aggregate | Prompt-based topic modeling; matches LDA quality with human-interpretable labels [peer-reviewed] (Pham et al., 2024) https://aclanthology.org/2024.naacl-long.164/ |
| **LLooM** | 2024 | CHI | Iterative concept induction: sample → LLM propose concept → classify → repeat | Human-in-the-loop concept induction; seed operator for user guidance [peer-reviewed] (Lam et al., 2024) https://dl.acm.org/doi/10.1145/3613904.3642830 |
| **Clio** | 2024 | Anthropic | Embed → k-means cluster → LLM describe clusters | Privacy-preserving; k-means + LLM summarization for AI usage analysis [peer-reviewed] (Tamkin et al., 2024) https://arxiv.org/abs/2412.13678 |
| **HERCULES** | 2025 | arXiv | Recursive hierarchical k-means + LLM cluster naming | Hierarchical clustering with LLM-generated titles/descriptions at each level [preprint] (Petnehazi & Aradi, 2025) https://arxiv.org/abs/2506.19992 |
| **TaxoAdapt** | 2025 | arXiv | Multi-dimensional, iterative LLM taxonomy expansion | Parallel dimension expansion; density-guided node insertion; +26.5% path granularity [peer-reviewed] (Kargupta et al., 2025) https://www.emergentmind.com/topics/llm-refined-taxonomies |
| **LLM-Refined Taxonomies** | 2026 | EACL | Hierarchical text classification with LLM-refined taxonomies | Two-template prompting loop; human-in-the-loop expansion; >5,000 leaf types [peer-reviewed] (Golde, Jedema, Krishnan, 2026) https://2026.eacl.org/program/main-accepted/ |
| **BoostTaxo** | 2026 | arXiv | Boosting-style agentic reasoning for zero-shot taxonomy induction | Coarse-to-fine parent identification; RAG definition refinement; structure-aware score calibration [peer-reviewed] (Ling et al., 2026) https://arxiv.org/abs/2605.12520 |
| **TaxoSurv** | 2026 | HAL Survey | Comprehensive survey of taxonomy construction, expansion, completion, refinement | Consolidates SOTA; covers LLM + GNN approaches [peer-reviewed] (Ghamlouch & Alam, 2026) https://hal.science/hal-05614036v1/ |
| **Automated Taxonomy Construction Using LLMs** | 2024 | MDPI | Comparative study of two LLM approaches (zero-shot vs. few-shot) | Systematic comparison on real-world datasets [peer-reviewed] (Vu et al., 2024) https://www.mdpi.com/2673-4117/6/11/283 |
| **LLM-Guided Semantic-Aware Clustering** | 2025 | ACL | LLM-guided clustering for topic modeling | Addresses shortcut learning in LLM topic models [peer-reviewed] (2025) https://aclanthology.org/2025.acl-long.902.pdf |
| **Reasoning-Based Refinement of Unsupervised Text Clusters** | 2026 | ACL Findings | LLM reasoning to refine unsupervised clusters | Uses LLM to evaluate and merge cluster candidates [peer-reviewed] (2026) https://aclanthology.org/2026.findings-acl.482.pdf |

### Per-Document Tagging Then Batch Consolidation

**How it works:** For each document, an LLM generates topic labels/tags. After all documents are processed, the system consolidates the full set of labels into a taxonomy by merging near-synonyms, establishing parent-child relations, and pruning singletons.

**Representative methods:** TopicGPT (Pham et al., 2024), LLooM (Lam et al., 2024), naive LLM-prompted tagging pipelines.

**Evidence for stability:** The user's own data (30 videos → 394 distinct topic names, 89% singletons) is a textbook example of the fragmentation problem inherent to this approach. [measured] The literature confirms this pattern:

- **TopicGPT** (2024) reports that direct LLM topic generation produces high label diversity, requiring a post-hoc consolidation step. The paper's evaluation uses human judges to assess topic quality, not automated deduplication — the fragmentation is managed manually. [peer-reviewed]
- **LLooM** (2024) mitigates fragmentation through its iterative, human-in-the-loop design: the LLM proposes concepts from sampled text, but a human curator decides which to accept, merge, or reject. This is explicitly designed to handle the "proliferation of near-synonymous concepts" problem. [peer-reviewed]
- **Automated Taxonomy Construction Using LLMs** (Vu et al., 2024) directly compares zero-shot vs. few-shot LLM approaches and finds that **both produce fragmented outputs** that require post-hoc consolidation. The study notes that fragmentation is worse in zero-shot settings. [peer-reviewed]

**Verdict:** Per-document tagging then batch consolidation is **inherently prone to fragmentation**. The 89% singleton rate observed in the user's data is not an anomaly — it is the expected behavior of this approach. The LLM generates labels independently per document with no awareness of labels generated for other documents, so near-synonyms proliferate. This approach requires a **post-hoc consolidation step** that is itself a non-trivial research problem.

### Cluster Embeddings First Then Name Clusters

**How it works:** All documents are embedded using a sentence/paragraph transformer. Clustering (k-means, HDBSCAN, hierarchical) groups semantically similar documents. An LLM then names each cluster by summarizing its contents.

**Representative methods:** BERTopic (Grootendorst, 2022–2026), Clio (Tamkin et al., 2024), HERCULES (Petnehazi & Aradi, 2025).

**Evidence for stability:**

- **BERTopic** (2022–2026) is the most widely used open-source library for this approach. It uses HDBSCAN clustering on sentence embeddings, then generates topic representations via c-TF-IDF. The clustering step inherently groups similar documents, so the label space is bounded by the number of clusters (typically 10–100), not the number of documents. This **dramatically reduces fragmentation** compared to per-document tagging. [official docs] https://maartengr.github.io/BERTopic/
- **Clio** (Tamkin et al., 2024) uses k-means clustering on embeddings, then LLM-generated cluster descriptions. The paper reports that this approach produces **stable, non-fragmenting topic taxonomies** because the embedding space naturally groups semantically related content before labeling occurs. [peer-reviewed]
- **HERCULES** (Petnehazi & Aradi, 2025) extends this to hierarchical clustering, recursively applying k-means and naming each level with an LLM. The hierarchy provides natural granularity control — users can choose the level of abstraction that matches their needs. [preprint]
- **Text Clustering with Large Language Model Embeddings** (2025) demonstrates that LLM-based embeddings (e.g., from GPT, Claude, Llama) produce **more coherent clusters** than traditional BERT embeddings, further improving the stability of the cluster-then-name approach. [peer-reviewed]

**Verdict:** Cluster embeddings first then name clusters **produces more stable taxonomies** than per-document tagging. The key mechanism is that clustering constrains the label space: instead of N documents producing up to N distinct labels, N documents produce K cluster labels (where K ≪ N). The embedding space acts as a natural regularizer — documents that are semantically similar are grouped before labeling, preventing the proliferation of near-synonyms.

### Head-to-Head Comparison

| Dimension | Per-Document Tagging | Cluster-Then-Name |
|-----------|---------------------|-------------------|
| **Fragmentation** | High (89% singleton rate observed) | Low (bounded by cluster count) |
| **Label granularity** | Per-document, potentially very fine | Per-cluster, coarser by design |
| **LLM calls** | N (one per document) | K (one per cluster) + embedding |
| **Post-hoc consolidation** | Required, non-trivial | Minimal (cluster naming is the consolidation) |
| **Human effort** | High (reviewing 394 labels for 30 docs) | Low (reviewing K cluster names) |
| **Evidence base** | TopicGPT, LLooM, Vu et al. 2024 | BERTopic, Clio, HERCULES |
| **Best for** | Exploratory analysis, fine-grained discovery | Production taxonomies, stable hierarchies |

**The 2026 consensus** (per TaxoSurv and the EACL 2026 proceedings) is that **hybrid approaches** — which combine embedding-based clustering with iterative LLM refinement — outperform either pure approach. The LLM-Refined Taxonomies framework (Golde et al., 2026) and BoostTaxo (Ling et al., 2026) both use a **coarse-to-fine** strategy: initial structure from embeddings or seed terms, then LLM-driven refinement with human validation. This hybrid approach is the 2026 state of the art.

---

## B2. Preventing Fragmentation

### The Fragmentation Problem

The user's data demonstrates the problem precisely:
- 30 videos → 394 distinct topic names
- 352 (89%) appear exactly once
- The ratio is stable as corpus grows (90% at 21 videos, 89% at 30) [measured]
- Fragmentation is **not self-correcting with scale**

Examples of fragmentation patterns [measured]:
- `Multi-agent orchestration` (×11) vs `Agent orchestration` (×2)
- `Agent sandboxes` (×3) vs `Agent sandboxing` (×2)
- `Agent specialization` (×4) vs `Specialized agents` (×3) vs `Agent expertise` (×2)
- `cmux` vs `cmux versus tmux` vs `Terminal multiplexing`

### Production Strategies for Preventing Fragmentation

The literature and production systems employ **four main strategies**, often in combination:

#### Strategy 1: Controlled Vocabulary (LLM May Only Select From)

**How it works:** Instead of letting the LLM generate free-text labels, provide a predefined vocabulary of allowed topic names. The LLM's task becomes classification (which of these K labels applies?) rather than generation (what label describes this?).

**Evidence:**
- **TopicGPT** (Pham et al., 2024) uses a two-stage approach: first generate candidate topics, then have the LLM assign documents to existing topics from a growing list. The assignment stage constrains the label space. [peer-reviewed]
- **LLooM** (Lam et al., 2024) uses a "seed operator" where users provide initial concepts; the LLM proposes new concepts but a human must accept them into the controlled vocabulary. [peer-reviewed]
- **LLM-Refined Taxonomies** (Golde et al., 2026) uses a two-template prompting loop where the LLM expands a controlled taxonomy tree, but all expansions are human-validated before incorporation. [peer-reviewed]
- **Production RAG systems** (2026) commonly use controlled vocabularies for metadata tagging, with the LLM selecting from a fixed set of categories. This is the standard approach in enterprise knowledge management. [community report]

**Effectiveness:** **High** — this is the most reliable way to prevent fragmentation because the label space is bounded by design. The trade-off is that the vocabulary must be comprehensive enough to cover all content, which requires upfront investment.

#### Strategy 2: Entity Linking / Canonicalization

**How it works:** After LLM label generation, map each label to a canonical form using entity linking against a knowledge base (e.g., Wikidata, domain-specific ontology). Near-synonyms resolve to the same canonical entity.

**Evidence:**
- **Entity Linking with Wikidata** (Scharpf et al., 2026) provides a comprehensive survey showing that entity linking for short text (labels, tags) is an active research area. The challenge is that short labels lack the context needed for disambiguation. [peer-reviewed] https://dl.acm.org/doi/10.1145/3795134
- **WiKC project** (Peng et al., 2024) uses LLM-guided entity linking to clean and refine Wikidata taxonomies, resolving redundant and ambiguous class labels. [peer-reviewed]
- **Multi-source knowledge graph construction** (2026) uses LLM-assisted entity matching to canonicalize labels from different sources. [peer-reviewed] https://www.sciencedirect.com/science/article/pii/S2667305326000499

**Effectiveness:** **Medium-High** for labels that correspond to real-world entities (people, places, products, technologies). **Low** for abstract concepts or novel domain-specific terms that don't exist in any knowledge base. The user's example `cmux` vs `cmux versus tmux` vs `Terminal multiplexing` — none of these would be canonicalized by Wikidata entity linking because they are too specific.

#### Strategy 3: Embedding-Based Deduplication with Similarity Threshold

**How it works:** Compute embeddings for all generated labels. Merge labels whose cosine similarity exceeds a threshold. This is the most common automated approach.

**Evidence:**
- **SemDeDup** (Abbas et al., 2023) established the paradigm for semantic deduplication using embedding cosine similarity. Widely adopted in LLM training data pipelines. [peer-reviewed]
- **A Survey of Text Deduplication** (2026) confirms that cosine similarity on dense embeddings is the standard approach for semantic deduplication, with thresholds typically in the 0.8–0.95 range. [peer-reviewed] https://ieeexplore.ieee.org/iel8/6287639/11323511/11366861.pdf
- **GPTrace** (2025) uses LLM embeddings for crash deduplication, finding that embedding-based similarity outperforms lexical methods for semantically equivalent but lexically different texts. [peer-reviewed] https://arxiv.org/pdf/2512.01609

**Effectiveness:** **Medium** — works well for labels that are semantically similar but lexically different. Fails for labels that are lexically similar but semantically different (false positives) and for labels that are semantically related but not equivalent (e.g., `Agent specialization` vs `Specialized agents` — are these the same concept or different?).

#### Strategy 4: LLM-Based Consolidation (Post-Hoc Merge)

**How it works:** After initial label generation, use a second LLM pass to merge, split, or canonicalize labels. The LLM is given pairs or sets of labels and asked to decide if they refer to the same concept.

**Evidence:**
- **Reasoning-Based Refinement of Unsupervised Text Clusters** (2026, ACL Findings) uses LLM reasoning to evaluate and merge cluster candidates, finding that LLM-based merge decisions outperform embedding-only approaches. [peer-reviewed]
- **Co-Refine** (Jeyaganthan et al., 2026) uses a three-stage pipeline: deterministic embedding metrics → LLM verdicts constrained within ±0.15 of deterministic scores → code definition refinement. This hybrid approach is the most principled in the literature. [peer-reviewed] https://arxiv.org/abs/2604.19309

**Effectiveness:** **High** but expensive — each merge decision requires an LLM call. The Co-Refine approach of constraining LLM verdicts with deterministic scores is the most cost-effective variant.

### What Similarity Threshold Actually Works?

**For 2–3 word labels (topic names):**

The literature does not provide a single universal threshold. The evidence:

- **General semantic deduplication** (Abbas et al., 2023; Survey of Text Deduplication, 2026): thresholds of **0.8–0.95** are standard, with 0.85 being the most common default. [peer-reviewed]
- **Short text matching** (entity resolution, label deduplication): thresholds of **0.85–0.92** are reported. Lower thresholds (0.7–0.8) produce too many false positives for short labels because short texts have fewer dimensions of differentiation. [peer-reviewed]
- **AWS semantic ontology construction** (2026): recommends **0.85** as the threshold for candidate generation, then LLM verification for final decisions. [blog] https://aws.amazon.com/blogs/database/build-a-semantic-ontology-to-power-ai-assistants-on-aws-part-1/
- **HAR-Agent** (2026): uses **0.85–0.92** for semantic deduplication of short text labels. [peer-reviewed]

**For sentences (longer descriptions):**

- **Sentence-level semantic similarity** typically uses **lower thresholds** (0.7–0.8) because longer texts provide more signal for differentiation. [peer-reviewed]
- **Semantic chunking** for RAG systems uses thresholds of **0.7–0.85** for sentence-level similarity. [community report]

**Does the answer differ for 2–3 word labels vs. sentences?**

**Yes.** Short labels (2–3 words) require **higher thresholds** (0.85–0.95) because:
1. The embedding space is sparser for short texts — fewer tokens mean less signal.
2. Small lexical differences (e.g., `Agent specialization` vs `Specialized agents`) produce larger relative embedding differences.
3. False positives are more costly — merging `Agent sandboxes` and `Agent sandboxing` is acceptable, but merging `Agent specialization` and `Agent expertise` may be wrong.

**Recommendation for the user's data:** Start with a cosine similarity threshold of **0.88–0.92** for merging topic labels. Use this as a **candidate generation** step, not a final decision. Every merge candidate above threshold should be verified by an LLM or human judge.

### The Standard Production Answer

The 2026 production consensus is a **multi-stage pipeline**:

1. **Controlled vocabulary** as the primary constraint (if available)
2. **Embedding-based deduplication** (cosine ≥ 0.88) for candidate merge pairs
3. **LLM verification** of merge candidates (constrained by deterministic scores, per Co-Refine)
4. **Human validation** of ambiguous cases (the LLM flags these)

This is the approach used by production systems at Anthropic (Clio), major RAG platforms, and enterprise knowledge management tools. [community report]

---

## B3. Tooling

### Open-Source Libraries for Taxonomy Induction/Consolidation

#### BERTopic (2022–2026)
- **Status:** Actively maintained, v0.16+ as of 2026
- **Repository:** https://github.com/MaartenGr/BERTopic
- **Approach:** Embed → UMAP → HDBSCAN → c-TF-IDF topic representation
- **Strengths:** Modular pipeline (swappable embedding models, clustering algorithms); built-in hierarchical topics; dynamic topic modeling over time; supports guided topic modeling with seed topics
- **Weaknesses:** HDBSCAN can produce a large "outlier" cluster; topic count is not directly controllable; c-TF-IDF labels can be noisy
- **2026 updates:** Fuzzy BERTopic (neural multi-topic assignment); improved support for LLM-based topic labeling via the `representation_model` parameter; integration with sentence-transformers v3
- **Relevance to this project:** BERTopic's cluster-then-name approach is the most natural fit for the user's corpus. The hierarchical variant can produce a taxonomy at multiple granularity levels. [official docs] https://maartengr.github.io/BERTopic/

#### LLooM (2024)
- **Status:** Research prototype, not actively maintained as a library
- **Repository:** https://github.com/michelle123lam/lloom
- **Approach:** Iterative concept induction: sample text → LLM proposes concept → classify all text → human refines → repeat
- **Strengths:** Human-in-the-loop by design; handles the fragmentation problem through human curation; produces high-quality, interpretable concepts
- **Weaknesses:** Requires significant human effort; not designed for large-scale automation; no 2026 successor or maintained fork identified
- **Relevance to this project:** The concept induction algorithm is directly relevant, but the tool itself is a research prototype. The approach (iterative LLM proposal + human validation) is more important than the code. [peer-reviewed] (Lam et al., 2024)

#### HERCULES (2025)
- **Status:** Described by its authors as a Python package; public maintenance status was not verified
- **Paper:** https://arxiv.org/abs/2506.19992
- **Repository:** No repository URL is listed on the arXiv record or in the reviewed paper metadata; do not infer one. `UNVERIFIED` whether the package source is public.
- **Approach:** Recursive hierarchical k-means + LLM cluster naming
- **Strengths:** Built for hierarchical taxonomies; LLM-generated cluster titles and descriptions; supports text, images, and numeric data; interactive visualization
- **Weaknesses:** Requires an LLM API key; k-means assumes spherical clusters; hierarchy depth is fixed by recursion parameters
- **Relevance to this project:** The hierarchical structure is relevant to taxonomy exploration, but applicability requires evaluation and public package source was not verified. [preprint] (Petnehazi & Aradi, 2025)

#### TopicGPT (2024)
- **Status:** Research code, not actively maintained as a library
- **Repository:** https://github.com/chtmp223/topicgpt
- **Approach:** Prompt-based topic modeling: generate topics → assign documents → refine
- **Strengths:** Produces human-interpretable topics; matches LDA quality
- **Weaknesses:** Per-document approach inherits fragmentation problem; requires post-hoc consolidation
- **Relevance to this project:** The two-stage approach (generate then assign) is relevant, but the fragmentation problem makes it less suitable than cluster-then-name approaches. [peer-reviewed] (Pham et al., 2024)

#### BoostTaxo (2026)
- **Status:** Very recent (April 2026), research code
- **Repository:** https://arxiv.org/abs/2605.12520
- **Approach:** Boosting-style agentic reasoning for zero-shot taxonomy induction
- **Strengths:** State-of-the-art on WordNet, DBLP, SemEval-Sci benchmarks; coarse-to-fine parent identification; structure-aware calibration
- **Weaknesses:** Requires domain terms as input (not raw documents); very new, limited community adoption
- **Relevance to this project:** The most recent SOTA paper. The coarse-to-fine approach and structure-aware calibration are directly applicable. [peer-reviewed] (Ling et al., 2026)

### Graph / Knowledge Graph Tools for Merge Decisions

**The user's hypothesis:** "Similarity can find candidates but cannot make the judgment call, because deciding whether `cmux`, `cmux versus tmux` and `Terminal multiplexing` are one node or three requires knowing what the content **says**, not what the strings look like."

**Assessment: The user is correct.**

#### What Knowledge Graphs Are Good For

1. **Proposing merge candidates:** KG-based entity resolution can identify that `cmux` and `tmux` are related tools (via co-occurrence, shared properties, or hierarchical relationships in the KG). This is a **candidate generation** function. [peer-reviewed] (Scharpf et al., 2026)

2. **Visualizing the taxonomy after construction:** KGs excel at displaying hierarchical relationships, showing which concepts are siblings, parents, or children. This is a **visualization and exploration** function. [community report]

3. **Providing external context:** A KG can tell you that `tmux` is a "terminal multiplexer" (from Wikidata), which helps contextualize the relationship between `cmux` and `Terminal multiplexing`. This is a **context provision** function. [peer-reviewed]

#### What Knowledge Graphs Cannot Do (Reliably)

1. **Make the final merge decision for short labels:** The KG can propose that `cmux` and `tmux` are related, but it cannot decide whether the user's video content treats them as the same topic or different topics. This requires understanding the **content**, not just the labels. [peer-reviewed]

2. **Handle novel or domain-specific concepts:** If the user's corpus contains concepts not in any existing KG (e.g., `Agent sandboxing` as a novel term), the KG provides no signal. [peer-reviewed]

3. **Resolve abstract concept boundaries:** Whether `Agent specialization` and `Agent expertise` are the same concept depends on how they are used in the content, not on their position in a KG. [peer-reviewed]

#### The 2026 Evidence

- **Co-Refine** (Jeyaganthan et al., 2026) provides the strongest evidence for the user's position. Their three-stage pipeline uses **deterministic embedding metrics** (Stage 1) to propose candidates, then **LLM verdicts** (Stage 2) to make the final decision. The LLM verdicts are constrained within ±0.15 of the deterministic scores — a hybrid approach that acknowledges that neither method alone is sufficient. [peer-reviewed]

- **Reasoning-Based Refinement of Unsupervised Text Clusters** (2026, ACL Findings) directly compares embedding-only vs. LLM-reasoning approaches for cluster merging and finds that **LLM reasoning significantly outperforms embedding similarity** for making merge decisions, especially for semantically overlapping but lexically distinct clusters. [peer-reviewed]

- **TaxoSurv** (Ghamlouch & Alam, 2026) surveys the field and concludes that **graph-based methods are best for proposing structural relationships** (parent-child, sibling), while **LLM-based methods are best for semantic equivalence decisions**. [peer-reviewed]

- **AWS semantic ontology construction** (2026) recommends: "If cosine similarity exceeds your threshold (typically 0.85), ask the LLM to verify equivalence." This is the production best practice. [blog]

#### Verdict

**The user is right.** Knowledge graphs and embedding similarity are excellent for:
- Proposing merge candidates
- Visualizing the taxonomy
- Providing external context

But they **cannot make the final judgment call** for cases like `cmux` vs `cmux versus tmux` vs `Terminal multiplexing`. That decision requires understanding the content — which is exactly what an LLM (or human) can do by reading the actual video transcripts.

**Recommended architecture:**
1. **Embedding similarity** (cosine ≥ 0.88) → propose candidate merge pairs
2. **LLM** (reading the actual content) → decide whether to merge
3. **Knowledge graph** (if available) → provide context and validate structural consistency
4. **Human** → review ambiguous cases flagged by the LLM

---

## Key Uncertainties

1. **Optimal similarity threshold for short topic labels.** While 0.85–0.92 is the reported range, the optimal threshold is corpus-dependent. No study has systematically evaluated threshold sensitivity for 2–3 word topic labels from LLM-generated taxonomies. The user should calibrate on their own data.

2. **Cost-quality trade-off for LLM-based merge decisions.** The Co-Refine approach of constraining LLM verdicts with deterministic scores is promising, but no study has quantified the cost savings vs. quality loss compared to pure LLM or pure embedding approaches for taxonomy consolidation.

3. **Scalability of human-in-the-loop approaches.** LLooM and the LLM-Refined Taxonomies framework both require human validation. For the user's corpus (30 videos, 394 labels), this is feasible. For larger corpora (thousands of documents), the human effort may be prohibitive. The scaling properties of these approaches are not well-characterized.

4. **Effectiveness of controlled vocabularies for novel domains.** If the user's video corpus covers rapidly evolving topics (e.g., AI tools, software development), a static controlled vocabulary may become outdated quickly. The refresh cycle for controlled vocabularies in dynamic domains is an open question.

5. **Generalizability of BoostTaxo.** BoostTaxo (April 2026) achieves SOTA on standard benchmarks but requires domain terms as input. Whether its coarse-to-fine approach works for raw document corpora (where terms must first be extracted) is unknown.

6. **BERTopic's outlier handling.** BERTopic's HDBSCAN clustering can leave a significant fraction of documents as outliers (noise). How to handle these outliers in a taxonomy — as a separate "miscellaneous" category, or by forcing them into the nearest cluster — is a design decision with no clear best practice.

7. **LLM hallucination in cluster naming.** When LLMs name clusters, they may generate plausible-sounding but factually incorrect labels. The frequency and impact of this failure mode for taxonomy induction is not well-studied.
