"""Recompute persisted evaluation checks without calling external services."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "results" / "eval_artifact_check.json"


def normalize(text: str) -> str:
    return " ".join((text or "").casefold().split())


def answer_number_terms(text: str) -> list[str]:
    terms = re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", text or "")
    words = re.findall(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b", (text or "").casefold())
    return list(dict.fromkeys(terms + words))


def main() -> None:
    questions = json.loads((ROOT / "eval" / "eval_questions.json").read_text(encoding="utf-8"))
    retrieval = json.loads((ROOT / "eval" / "results" / "retrieval.json").read_text(encoding="utf-8"))
    ragas = json.loads((ROOT / "eval" / "results" / "ragas.json").read_text(encoding="utf-8"))
    dedup = json.loads((ROOT / "eval" / "results" / "dedup.json").read_text(encoding="utf-8"))
    sharding = json.loads((ROOT / "eval" / "results" / "sharding.json").read_text(encoding="utf-8"))

    question_by_id = {row["query_id"]: row for row in questions}
    excerpt_checks = []
    for row in questions:
        if not row.get("answerable"):
            continue
        refs = [ref for ref in row.get("source_references", []) if ref.get("clause_id") and ref.get("excerpt")]
        terms = answer_number_terms(row.get("ground_truth_answer", ""))
        absent = [term for term in terms if term not in normalize(" ".join(ref.get("excerpt", "") for ref in refs))]
        if absent:
            excerpt_checks.append({"query_id": row["query_id"], "missing_answer_number_terms": absent, "mapped_clause_ids": row["relevant_clause_ids"]})

    query_rows = {(r["query_id"], r["variant"]): r for r in retrieval["query_results"]}
    manual_rows = []
    for query_id in [f"q{i:03d}" for i in range(1, 6)]:
        question = question_by_id[query_id]
        relevant = set(question.get("relevant_clause_ids", []))
        answerable = bool(question.get("answerable") and relevant)
        for variant in ("dense_only", "bm25_only", "hybrid_rrf"):
            result = query_rows[(query_id, variant)]
            unique = list(dict.fromkeys(result["retrieved_clause_ids"]))
            hit = bool(set(unique[:5]) & relevant) if answerable else None
            rr10 = next((1 / rank for rank, clause_id in enumerate(unique[:10], start=1) if clause_id in relevant), 0.0) if answerable else None
            manual_rows.append({
                "query_id": query_id,
                "variant": variant,
                "answerable_by_dataset": answerable,
                "recomputed_hit_at_5": hit,
                "stored_hit_at_5": result["hit_at_k"],
                "recomputed_mrr_at_10": rr10,
                "stored_reciprocal_rank_at_10": result["reciprocal_rank_at_10"],
                "matches_stored": hit == result["hit_at_k"] and rr10 == result["reciprocal_rank_at_10"],
            })

    potential_false_unanswerable = []
    ragas_rows = {row["query_id"]: row for row in ragas.get("per_question", [])}
    for query_id in ("g01_009", "g01_010"):
        row = question_by_id[query_id]
        evidence = " ".join(ragas_rows.get(query_id, {}).get("retrieved_contexts", []))
        cue = "Flat No. 402" if query_id == "g01_009" else "sixty (60) days"
        potential_false_unanswerable.append({
            "query_id": query_id,
            "dataset_answerable": row["answerable"],
            "retrieved_context_contains_supporting_cue": cue.casefold() in evidence.casefold(),
            "supporting_cue": cue,
        })

    output = {
        "source_files": ["eval/eval_questions.json", "eval/results/retrieval.json", "eval/results/ragas.json", "eval/results/dedup.json", "eval/results/sharding.json"],
        "gold_set": {
            "question_count": len(questions),
            "answerable_count": sum(bool(row["answerable"] and row["relevant_clause_ids"]) for row in questions),
            "all_marked_needs_human_review": all(row.get("review_status") == "needs human review" for row in questions),
            "answerable_mapped_excerpts_missing_numeric_or_number_word": excerpt_checks,
            "potential_false_unanswerable_rows": potential_false_unanswerable,
        },
        "manual_retrieval_recompute_first_five": manual_rows,
        "manual_recompute_matches_harness": all(row["matches_stored"] for row in manual_rows),
        "retrieval_summary": {
            "question_count": retrieval["question_count"],
            "answerable_count": retrieval["answerable_question_count"],
            "top_k": retrieval["top_k"],
            "mrr_k": retrieval["mrr_k"],
            "variants": retrieval["results"],
        },
        "ragas_coverage": {
            "question_count": ragas["question_count"],
            "eligible_answerable_count": ragas["eligible_answerable_count"],
            "quota_exhausted": ragas["quota_exhausted"],
            "metrics": ragas["metrics"],
            "answer_generation_scope": ragas["answer_generation_scope"],
        },
        "dedup_measurement": dedup,
        "sharding_measurement": sharding,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)
    print("manual_recompute_matches_harness=", output["manual_recompute_matches_harness"])
    print("mapping_excerpt_issues=", len(excerpt_checks))
    print("potential_false_unanswerable=", potential_false_unanswerable)


if __name__ == "__main__":
    main()
