# Golden RAG Evaluation Dataset

## Dataset summary

- **Questions:** 50
- **Answerable:** 45
- **Unanswerable:** 5
- **Multi-context questions:** 14
- **Verification labels:** {'NEEDS_REVIEW': 45, 'UNANSWERABLE': 5}
- **RAGAS input:** `golden_ragas.json` follows the fields consumed by `eval.ragas_benchmark`; run with `python -m eval.ragas_benchmark --dataset eval/golden_ragas.json`.
- **Exact evidence:** extracted from the live clause records used by the evaluator; every answerable item carries the clause IDs used as retrieval relevance labels. Physical PDF page numbers are 1-based.
- **Sources:** fictional rent agreement `a382301a-b58d-422b-9faa-934299093e6b.pdf` and draft house-sale template `e475bf8e-ea68-4956-a431-3a1f9ca3b486.pdf`. IDs are the live backend document IDs; source PDF SHA-256 hashes are in JSONL metadata.

## Category distribution

| Category | Count | Share |
|---|---:|---:|
| clause_specific | 10 | 20% |
| comparison | 5 | 10% |
| complex_contextual | 5 | 10% |
| factual_extraction | 10 | 20% |
| multi_hop | 7 | 14% |
| numerical_date | 8 | 16% |
| unanswerable | 5 | 10% |


## Review and limits

- Questions and answers were LLM-assisted, so every answerable entry is marked `NEEDS_REVIEW` until a human verifies it. They can be run for provisional RAGAS values, but those scores must not be presented as final gold-standard evaluation results before review.
- Unanswerable items use the required standard answer and empty reference-context arrays. The sale template has literal blanks for monetary/date fields.
- The rent document is explicitly fictional and for demonstration/testing; this dataset reports its text, not legal advice. The sale PDF is an unfilled draft template.
- Other repository documents were excluded: the scanned Law Commission report produced noisy OCR; the Constitution and contract-law textbook are outside this focused contract fixture set.
- Clause contexts use the live indexed clause text rather than whole PDF pages. Replacement glyphs from extraction were normalized to em dashes; visually inspect those punctuation marks.
- Retrieval results and partial RAGAS scores are in `results/golden_evaluation_report.md` and `results/golden_evaluation.json`. RAGAS uses Groq `openai/gpt-oss-20b`; the partial run scored only a subset of the 45 answerable questions before the provider token limit. See the results report for the exact coverage.
