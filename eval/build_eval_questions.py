from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from eval.common import BACKEND, ROOT, fetch_live_clause_rows


def build() -> list[dict]:
    source = BACKEND / "evaluation" / "datasets" / "retrieval_gold_v2.jsonl"
    gold = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = fetch_live_clause_rows()
    by_doc: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_doc[row["document_id"]].append(row)
    doc_text = {
        doc_id: " ".join((r.get("text") or "") for r in clauses[:30]).lower()
        for doc_id, clauses in by_doc.items()
    }
    rent_doc = next((d for d, t in doc_text.items() if "residential house rent agreement" in t), None)
    sale_doc = next((d for d, t in doc_text.items() if "agreement for sale" in t), None)
    if not rent_doc or not sale_doc:
        raise RuntimeError("The live database must contain the rent and sale test documents used by retrieval_gold_v2.")

    old_docs = defaultdict(list)
    for item in gold:
        old_docs[item["document_id"]].append(item)
    legacy_target = {}
    for old_id, items in old_docs.items():
        joined = " ".join(
            f"{item['query']} {item.get('reference_answer', '')}" for item in items
        ).lower()
        rental_terms = re.search(r"\b(rent|tenant|landlord|premises)\b", joined)
        legacy_target[old_id] = rent_doc if rental_terms else sale_doc

    output = []
    for item in gold:
        target_doc = legacy_target[item["document_id"]]
        relevant = []
        for old_clause_id in item.get("relevant_clause_ids", []):
            match = re.search(r"clause-(\d+)$", old_clause_id)
            if not match:
                raise RuntimeError(f"Cannot map source clause identifier {old_clause_id}")
            target_clause_id = f"{target_doc}-clause-{match.group(1)}"
            clause = next((r for r in by_doc[target_doc] if r["clause_id"] == target_clause_id), None)
            if clause is None:
                raise RuntimeError(f"Mapped source clause is absent: {target_clause_id}")
            relevant.append(target_clause_id)
        source_refs = []
        for clause_id in relevant:
            clause = next(r for r in by_doc[target_doc] if r["clause_id"] == clause_id)
            source_refs.append({
                "document_id": target_doc,
                "clause_id": clause_id,
                "heading": clause.get("heading"),
                "source_start": clause.get("source_start"),
                "source_end": clause.get("source_end"),
                "excerpt": clause.get("text", "")[:1200],
            })
        if not source_refs:
            source_refs.append({"document_id": target_doc, "clause_id": None, "excerpt": None})
        output.append({
            "query_id": item["query_id"],
            "document_id": target_doc,
            "question": item["query"],
            "ground_truth_answer": item.get("reference_answer", ""),
            "answerable": bool(item.get("answerable", True)),
            "category": item.get("category", "unspecified"),
            "relevant_clause_ids": relevant,
            "source_references": source_refs,
            "question_origin": "repository retrieval_gold_v2; provenance is not fully recorded",
            "review_status": "needs human review",
        })
    return output


if __name__ == "__main__":
    path = ROOT / "eval" / "eval_questions.json"
    path.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {path} with {len(json.loads(path.read_text(encoding='utf-8')))} questions")
