# Strict Hybrid Retrieval and RAGAS Evaluation

## Runtime retrieval architecture

~~~text
User query + document ID
          |
          +------------------------------+
          |                              |
          v                              v
Dense retrieval                    BM25 retrieval
BGE-large-en-v1.5                  BM25 Okapi
ChromaDB cosine                    Same indexed chunk corpus
Top 20 chunks                      Top 20 chunks
          |                              |
          +--------------+---------------+
                         |
                         v
               Reciprocal Rank Fusion
               RRF constant = 60
               Fuse by chunk_id
               Keep best 20 candidates
                         |
                         v
                  Cross-Encoder
          cross-encoder/ms-marco-MiniLM-L6-v2
                         |
                         v
                 Final top 5 chunks
                         |
                         v
                 Evidence assembly
             chunk ID, clause ID, source span
                         |
                         v
              Groq-hosted Llama 3 generation
                         |
                         v
              Grounded answer + citations
~~~

Dense query embeddings use the BGE short-query retrieval instruction; stored passage embeddings remain instruction-free. Chroma collection names include the embedding model identifier. Page-shard extraction chunks are stored separately from clause-linked retrieval chunks. Both dense and BM25 retrieval operate over the same structure-aware clause chunks, with stable chunk IDs and source offsets.

The cross-encoder receives query/chunk-text pairs and ranks each candidate. Its raw scores are ranking scores, not calibrated probabilities.

## Strict failure policy

The chat path does not silently switch providers or synthesize a response after an upstream failure.

- ChromaDB initialization or query failures raise an error.
- The configured embedding model must load successfully and is used explicitly.
- BM25 candidates with zero relevance are excluded.
- Empty queries are rejected.
- RRF requires chunk IDs and fails on malformed candidates.
- The cross-encoder must load and score every fused candidate; errors propagate.
- Indexing requires the configured embedding model and explicit embeddings.
- Groq is the only generation provider. `GROQ_API_KEY` and `GROQ_MODEL` configure chatbot, classification, explanation, and risk generation.
- Empty retrieval produces an explicit abstention with no citations.
- The model proposes clause IDs and verbatim quotes; the application resolves them against retrieved chunks and validates exact source offsets.
- Provider, retrieval, embedding, or reranker failures are surfaced to the caller.

## Runtime configuration

| Setting | Default |
|---|---|
| Dense embedding model | `BAAI/bge-large-en-v1.5` |
| Query embedding instruction | `Represent this sentence for searching relevant passages:` |
| Chroma collection namespace | Model-specific clause-retrieval collection |
| Sparse retriever | BM25 Okapi over the same chunks |
| Dense candidate count | 20 |
| Sparse candidate count | 20 |
| RRF constant | 60 |
| Fused candidate count | 20 |
| Cross-encoder | `cross-encoder/ms-marco-MiniLM-L6-v2` |
| Cross-encoder batch size | 16 |
| Final context count | 5 |
| Generation provider | Groq |
| Generation model | `GROQ_MODEL`, default `llama-3.1-8b-instant` |

Changing the embedding model requires rebuilding the relevant ChromaDB index with the same model and dimensions.

## Evaluation

### Retrieval comparison

~~~bash
poetry run python backend/evaluation/run_retrieval_ragas_eval.py --top-k 5
~~~

This compares Dense only, BM25 only, Dense + BM25 + RRF, and hybrid retrieval with cross-encoder reranking. It writes query-level CSV results and a JSON summary. RAGAS judge metrics require `GROQ_API_KEY`; pass `--skip-ragas` to calculate deterministic IR metrics without judge API calls.

### End-to-end RAGAS

~~~bash
poetry run python backend/evaluation/run_ragas_eval.py --top-k 5 --candidate-k 20
~~~

This uses the production `RAGService.chat()` path with strict indexing, hybrid retrieval, cross-encoder reranking, evidence assembly, and Groq generation. It uses an isolated temporary ChromaDB collection and does not persist evaluation chat messages. RAGAS judge calls use Groq; judge embeddings use the configured Hugging Face embedding model.

## Metrics

Deterministic retrieval metrics include Recall, Precision, Hit Rate, MRR, and nDCG at configured ranks. RAGAS metrics include Context Precision, Context Recall, Faithfulness, Answer Correctness, and Answer Relevancy. The end-to-end report also records citation precision/recall, exact quote match, citation span accuracy, abstention accuracy, latency percentiles, retrieval traces, metric errors, and per-metric coverage. Failed judge calls remain errors and are not converted to zero scores.

Evaluation metrics are evidence about a labeled sample, not proof that the system cannot hallucinate. Maintain a manually reviewed, held-out dataset with multiple documents, query types, paraphrases, multi-clause questions, and unanswerable questions. Review each answer and its cited source span.

## Reproducibility

Record the dataset version, Groq model, embedding model, cross-encoder, RAGAS version, environment, and evaluator arguments with each experiment. The previously committed benchmark artifact was produced with Gemini and remains historical provenance; it is not a Groq result. Cross-encoder scores are ranking logits, not confidence probabilities.
