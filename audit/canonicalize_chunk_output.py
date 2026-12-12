"""Keep the last valid JSON result and create reviewable, de-identified samples."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path(__file__).resolve().parent / "results"
RAW = RESULTS / "live_chunk_quality.json"


def main() -> None:
    text = RAW.read_text(encoding="utf-8-sig")
    decoder = json.JSONDecoder()
    pos = 0
    objects = []
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos == len(text):
            break
        value, pos = decoder.raw_decode(text, pos)
        objects.append(value)
    if not objects:
        raise SystemExit("No JSON object found in captured chunk audit output.")
    data = objects[-1]
    data["capture_note"] = f"Captured {len(objects)} JSON object(s) during iterative audit-tool runs; this file retains the latest complete object. The script itself prints one object per invocation."

    question_rows = json.loads((ROOT / "eval" / "eval_questions.json").read_text(encoding="utf-8"))
    legal_ids = list(dict.fromkeys(row["document_id"] for row in question_rows))
    aliases = {doc_id: f"doc-{i}" for i, doc_id in enumerate(legal_ids, start=1)}
    data["random_chunk_neighbors"] = [
        group for group in data["random_chunk_neighbors"]
        if group.get("document_id") in aliases
    ]
    for group in data["random_chunk_neighbors"]:
        alias = aliases[group["document_id"]]
        group["document_id"] = alias
        group["clause_id"] = group["clause_id"].replace(legal_ids[list(aliases.values()).index(alias)], alias, 1)
        group["selected_chunk_id"] = group["selected_chunk_id"].replace(legal_ids[list(aliases.values()).index(alias)], alias, 1)
        for neighbor in group["neighbors"]:
            neighbor["chunk_id"] = neighbor["chunk_id"].replace(legal_ids[list(aliases.values()).index(alias)], alias, 1)

    RAW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Random Chunk Samples for Manual Review",
        "",
        "Seed: 42. Ten random chunks were selected from the stored multi-page rent and sale agreement PDFs; each selection includes its immediate chunk neighbors within the same clause. The unrelated one-page PDF in the live development database is excluded from verbatim samples.",
        "",
    ]
    for i, group in enumerate(data["random_chunk_neighbors"], start=1):
        lines += [f"## Sample {i} — {group['document_id']} / {group['clause_id']}", ""]
        for neighbor in group["neighbors"]:
            lines += [f"### {neighbor['relation']}", "", "```text", neighbor["text"], "```", ""]
    (RESULTS / "chunk_samples.md").write_text("\n".join(lines), encoding="utf-8")

    page_lines = ["# OCR Page Samples", "", "Seed: 42. Ten pages sampled from the two multi-page agreement PDFs. Text is from stored OCR/extraction results; this is not a comparison against rendered PDF images.", ""]
    for sample in data["ocr_page_samples"]:
        page_lines += [f"## doc-{sample['document_sample_id']} page {sample['page_number']}", "", "```text", sample["text"], "```", ""]
    (RESULTS / "ocr_page_samples.md").write_text("\n".join(page_lines), encoding="utf-8")
    print("latest_object_index=", len(objects))
    print("canonical_json=", RAW)
    print("chunk_samples=", RESULTS / "chunk_samples.md")
    print("ocr_samples=", RESULTS / "ocr_page_samples.md")


if __name__ == "__main__":
    main()
