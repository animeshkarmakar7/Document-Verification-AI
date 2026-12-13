# Golden Dataset Evaluation Results

Generated (UTC): 2026-12-13T17:07:42.440267+00:00

Dataset: `eval/golden_ragas.json` — 50 questions (45 answerable, 5 unanswerable).

## Retrieval ablation

Measured locally using the final dataset. Hit@5 and MRR@10 are over 45 answerable questions; latency samples cover all 50 questions.

| Retriever | Hit@5 | MRR@10 | p50 latency (ms) | p95 latency (ms) |
|---|---:|---:|---:|---:|
| dense_only | 0.9556 | 0.9119 | 283.823 | 337.283 |
| bm25_only | 0.8889 | 0.8624 | 7.201 | 9.683 |
| hybrid_rrf | 0.9556 | 0.8965 | 283.166 | 328.258 |

## RAGAS using Groq (partial)

Provider/model: Groq / `openai/gpt-oss-20b`. The answer generator and metric judge use the same Groq model.

| Metric | Mean | Scored | Eligible | Coverage |
|---|---:|---:|---:|---:|
| context_precision | 0.8920 | 12 | 45 | 26.7% |
| context_recall | 1.0000 | 12 | 45 | 26.7% |
| faithfulness | 0.8788 | 11 | 45 | 24.4% |
| answer_relevancy | 0.8533 | 11 | 45 | 24.4% |

Groq stopped scoring after its token-per-day limit was reached. The cached raw output is `golden_ragas_groq.json`; the runner is resumable because completed answers/scores are stored in `groq_cache.sqlite3`. Retry guidance recorded by the provider was approximately 15.5 minutes. These means include only successfully scored questions; they are partial and not representative averages.

## Review status

All answerable references remain `NEEDS_REVIEW`. Treat these measured values as provisional until the questions and answers are human-reviewed. RAGAS generated evaluation answers from retrieved contexts; it did not call `RAGService.chat` directly.
