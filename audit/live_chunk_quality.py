"""Read-only chunk/OCR audit against the currently running LegalDocAi DB.

Run from PowerShell at repo root:
  Get-Content audit/live_chunk_quality.py -Raw | docker exec -i -w /app legal-backend python - | Set-Content audit/results/live_chunk_quality.json -Encoding utf8

This reads OCR and clause rows and creates only a temporary Chroma directory.
It does not change the app database or persistent vector index.
"""
from __future__ import annotations

import json
import logging
import random
import re
import statistics
from pathlib import Path

from sqlalchemy import select

from app.database.database import SessionLocal, engine
from app.models.clause import Clause
from app.models.document import Document
from app.models.ocr_result import OCRResult
from app.services.vector_store_service import VectorStoreService
from langchain_text_splitters import RecursiveCharacterTextSplitter


def percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, int((len(ordered) - 1) * p + 0.999999)))]


def sentence_end(text: str) -> bool:
    return bool(re.search(r"[.!?][\"'’”)]?\s*$", text.rstrip()))


def main() -> None:
    logging.disable(logging.CRITICAL)
    engine.echo = False
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    rng = random.Random(42)
    with SessionLocal() as db:
        docs = db.scalars(select(Document).order_by(Document.created_at, Document.id)).all()
        ocr_rows = db.scalars(select(OCRResult)).all()
        clauses = db.scalars(select(Clause).order_by(Clause.document_id, Clause.order_index)).all()

    ocr_by_doc = {row.document_id: row for row in ocr_rows}
    clauses_by_doc: dict[str, list[Clause]] = {}
    for clause in clauses:
        clauses_by_doc.setdefault(clause.document_id, []).append(clause)

    # Invoke the production method without constructing Chroma or loading the encoder.
    store = object.__new__(VectorStoreService)
    store.text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1200,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", "; ", ", ", " "],
    )
    doc_chunks: dict[str, list[tuple[Clause, object]]] = {}
    all_chunks = []
    for doc in docs:
        rows = []
        for clause in clauses_by_doc.get(doc.id, []):
            for chunk in store.chunk_clause(clause):
                rows.append((clause, chunk))
                all_chunks.append((doc.id, clause, chunk))
        doc_chunks[doc.id] = rows

        char_lengths = [len(chunk.text) for _, _, chunk in all_chunks]
        tokenizer_status = "UNVERIFIED: model tokenizer assets are not loaded by this read-only audit."
        token_lengths: list[int] = []
        tiny_count = sum(length < 100 for length in char_lengths)
        oversized_count = sum(length > 1200 for length in char_lengths)

        start_mid = 0
        end_mid = 0
        for _, clause, chunk in all_chunks:
            local_start = chunk.source_start - clause.source_start
            local_end = chunk.source_end - clause.source_start
            if local_start > 0 and not sentence_end(clause.text[:local_start]):
                start_mid += 1
            if local_end < len(clause.text) and not sentence_end(chunk.text):
                end_mid += 1

        heading_only_re = re.compile(
            r"^(?:\d+(?:\.\d+)*[.)]?|\([a-zA-Z0-9]+\)|(?:section|clause|article|part)\s+[\w.]+)\s*$",
            re.IGNORECASE,
        )
        heading_only = [
            (doc_id, clause, chunk)
            for doc_id, clause, chunk in all_chunks
            if heading_only_re.fullmatch(chunk.text.strip())
        ]

        provenance_checked = 0
        provenance_exact = 0
        metadata_complete = 0
        for doc in docs:
            source = (ocr_by_doc.get(doc.id).text if ocr_by_doc.get(doc.id) else "")
            for clause, chunk in doc_chunks.get(doc.id, []):
                provenance_checked += 1
                if source[chunk.source_start : chunk.source_end] == chunk.text:
                    provenance_exact += 1
                md = chunk.metadata
                if (
                    md.get("document_id") == doc.id
                    and md.get("page_start", 0) > 0
                    and md.get("page_end", 0) > 0
                    and md.get("source_start") is not None
                    and md.get("source_end") is not None
                    and md.get("chunk_index") is not None
                ):
                    metadata_complete += 1

        repeated_lines: dict[str, int] = {}
        page_samples = []
        page_candidates = []
        for doc_idx, doc in enumerate(docs, start=1):
            row = ocr_by_doc.get(doc.id)
            pages = (row.layout or {}).get("pages", []) if row else []
            for page in pages:
                text = page.get("text", "")
                lines = [re.sub(r"\s+", " ", ln).strip().lower() for ln in text.splitlines()]
                edge_lines = [ln for ln in lines[:3] + lines[-3:] if len(ln) >= 4]
                for line in set(edge_lines):
                    repeated_lines[line] = repeated_lines.get(line, 0) + 1
                if row and row.page_count >= 3:
                    page_candidates.append(
                        {"document_sample_id": doc_idx, "page_number": page.get("page_number"), "text": text}
                    )
        if page_candidates:
            page_samples = rng.sample(page_candidates, min(10, len(page_candidates)))

        legal_sample_chunks = [
            row for row in all_chunks
            if ocr_by_doc.get(row[0]) and ocr_by_doc[row[0]].page_count >= 3
        ]
        sampled = rng.sample(legal_sample_chunks, min(10, len(legal_sample_chunks))) if legal_sample_chunks else []
        sample_groups = []
        for doc_id, clause, chunk in sampled:
            rows = doc_chunks[doc_id]
            pos = next(i for i, (_, candidate) in enumerate(rows) if candidate.chunk_id == chunk.chunk_id)
            neighbors = []
            for i in range(max(0, pos - 1), min(len(rows), pos + 2)):
                _, item = rows[i]
                neighbors.append({"relation": "previous" if i < pos else "next" if i > pos else "selected", "chunk_id": item.chunk_id, "text": item.text})
            sample_groups.append({"document_id": doc_id, "clause_id": clause.clause_id, "selected_chunk_id": chunk.chunk_id, "neighbors": neighbors})

        output = {
            "read_only": True,
            "seed": 42,
            "sample_scope": "manual OCR/chunk samples restricted to PDFs with >=3 pages; aggregate metrics include all stored PDFs.",
            "documents": [
                {
                    "sample_id": i,
                    "page_count": ocr_by_doc[d.id].page_count if d.id in ocr_by_doc else None,
                    "ocr_provider": ocr_by_doc[d.id].provider if d.id in ocr_by_doc else None,
                    "clause_count": len(clauses_by_doc.get(d.id, [])),
                    "chunk_count": len(doc_chunks.get(d.id, [])),
                }
                for i, d in enumerate(docs, start=1)
            ],
            "total_chunks": len(all_chunks),
            "chars": {
                "min": min(char_lengths) if char_lengths else None,
                "median": statistics.median(char_lengths) if char_lengths else None,
                "p95": percentile(char_lengths, 0.95),
                "max": max(char_lengths) if char_lengths else None,
                "tiny_under_100": tiny_count,
                "oversized_over_1200": oversized_count,
            },
            "tokens": {"status": tokenizer_status, "model_token_lengths": token_lengths},
            "sentence_boundary_heuristic": {
                "chunk_starts_after_nonterminal_text": start_mid,
                "chunk_ends_before_nonterminal_text": end_mid,
                "note": "Heuristic based on clause-relative offsets and terminal punctuation; not a linguistic parser.",
            },
            "numbered_heading_only_chunks": len(heading_only),
            "metadata": {
                "chunks_with_doc_id_source_offsets_chunk_index_and_nonzero_page_range": metadata_complete,
                "chunks_missing_or_zero_page_range": len(all_chunks) - metadata_complete,
                "provenance_checked": provenance_checked,
                "provenance_exact_matches": provenance_exact,
            },
            "repeated_page_edge_lines": [
                {"line": line, "pages_with_line": count}
                for line, count in sorted(repeated_lines.items(), key=lambda x: (-x[1], x[0]))
                if count >= 2
            ],
            "ocr_page_samples": page_samples,
            "random_chunk_neighbors": sample_groups,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
