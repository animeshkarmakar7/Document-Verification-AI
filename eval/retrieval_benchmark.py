from __future__ import annotations

import argparse
import gc
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from eval.common import RESULTS, environment, load_live_clauses, seed_everything, write_json

VARIANTS = ("dense_only", "bm25_only", "hybrid_rrf")


def run(dataset: Path, top_k: int = 5, runs: int = 1) -> dict:
    seed_everything()
    from app.services.vector_store_service import VectorStoreService
    from evaluation.metrics import percentile
    from evaluation.retrievers import RetrievalVariants

    records = json.loads(dataset.read_text(encoding="utf-8"))
    doc_ids = list(dict.fromkeys(r["document_id"] for r in records))
    clauses_by_doc, _ = load_live_clauses(doc_ids)
    from app.config.settings import settings

    per_variant = {v: defaultdict(list) for v in VARIANTS}
    rows = []
    with __import__("tempfile").TemporaryDirectory(prefix="legaldocai-retrieval-", ignore_cleanup_errors=True) as temp_dir:
        store = VectorStoreService(persist_directory=temp_dir)
        for doc_id, clauses in clauses_by_doc.items():
            indexed = store.index_document_clauses(doc_id, clauses, force=True)
            if indexed < 1:
                raise RuntimeError(f"No chunks were indexed for {doc_id}")
        retrieval = RetrievalVariants(store)
        for record in records:
            doc_id = record["document_id"]
            clauses = clauses_by_doc[doc_id]
            relevant = set(record["relevant_clause_ids"])
            for variant in VARIANTS:
                elapsed = []
                result = []
                for _ in range(runs):
                    start = time.perf_counter()
                    result = getattr(retrieval, variant)(doc_id, record["question"], clauses, max(top_k, 10))
                    elapsed.append((time.perf_counter() - start) * 1000)
                found = []
                seen = set()
                for hit in result:
                    if hit.clause_id not in seen:
                        seen.add(hit.clause_id)
                        found.append(hit.clause_id)
                answerable = record["answerable"] and bool(relevant)
                hit_at_k = bool(set(found[:top_k]) & relevant) if answerable else None
                rr = next((1.0 / rank for rank, item in enumerate(found[:10], 1) if item in relevant), 0.0) if answerable else None
                p50, p95 = percentile(elapsed, 50), percentile(elapsed, 95)
                if answerable:
                    per_variant[variant]["hit_at_k"].append(float(hit_at_k))
                    per_variant[variant]["mrr_at_10"].append(rr)
                per_variant[variant]["p50"].append(p50)
                per_variant[variant]["p95"].append(p95)
                rows.append({
                    "query_id": record["query_id"], "variant": variant,
                    "retrieved_clause_ids": found, "hit_at_k": hit_at_k,
                    "reciprocal_rank_at_10": rr,
                    "latency_ms_p50": p50, "latency_ms_p95": p95,
                })
            print(f"Evaluated retrieval {record['query_id']} ({len(rows)} variant rows)", flush=True)
        summary = {
            "dataset": str(dataset), "question_count": len(records),
            "answerable_question_count": sum(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records),
            "top_k": top_k, "mrr_k": 10,
            "candidate_k": settings.RETRIEVAL_CANDIDATE_K, "rrf_k": settings.RRF_K,
            "embedding_model": store.model_name,
            "results": {
                v: {
                    "hit_at_k": statistics.mean(per_variant[v]["hit_at_k"]) if per_variant[v]["hit_at_k"] else None,
                    "mrr_at_10": statistics.mean(per_variant[v]["mrr_at_10"]) if per_variant[v]["mrr_at_10"] else None,
                    "latency_ms_p50": percentile(per_variant[v]["p50"], 50),
                    "latency_ms_p95": percentile(per_variant[v]["p95"], 95),
                    "latency_samples": len(per_variant[v]["p50"]),
                } for v in VARIANTS
            },
            "query_results": rows,
        }
        del retrieval
        del store
        gc.collect()
        return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path(__file__).with_name("eval_questions.json"))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    result = run(args.dataset, args.top_k, args.runs)
    write_json(RESULTS / "retrieval.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "query_results"}, indent=2))


if __name__ == "__main__":
    main()
