from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from eval import dedup_benchmark, ragas_benchmark, retrieval_benchmark, sharding_benchmark
from eval.common import BACKEND, RESULTS, ROOT, environment, write_json


def _run_test_suite() -> dict:
    command = [sys.executable, "-m", "pytest", "backend/tests", "tests", "-q"]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    output = (completed.stdout + "\n" + completed.stderr).strip()
    passed = sum(int(n) for n in re.findall(r"(\d+) passed", output))
    failed = sum(int(n) for n in re.findall(r"(\d+) failed", output))
    errors = sum(int(n) for n in re.findall(r"(\d+) error", output))
    skipped = sum(int(n) for n in re.findall(r"(\d+) skipped", output))
    return {
        "command": " ".join(command), "exit_code": completed.returncode,
        "passed": passed, "failed": failed, "errors": errors, "skipped": skipped,
        "output_tail": output[-5000:],
    }


def _report(results: dict) -> str:
    dedup = results.get("dedup", {})
    shard = results.get("sharding", {})
    retrieval = results.get("retrieval", {})
    ragas = results.get("ragas", {})
    tests = results.get("tests", {})
    env = results["environment"]
    lines = [
        "# LegalDocAI Evaluation Report", "",
        f"Generated: {results['generated_at']}", "",
        "## Environment", "",
        f"- Python: `{env['python']}`; OS: `{env['platform']}`",
        f"- CPU: `{env['processor']}` ({env['cpu_count']} logical CPUs); RAM: {env.get('ram_gb') or 'not detected'} GB; GPU(s): `{'; '.join(env.get('physical_gpus', [])) or env['gpu'] or 'not detected'}`; PyTorch CUDA available: {env.get('pytorch_cuda_available', False)}",
        f"- Embeddings: `{env['embedding_model']}`; reranker: `{env['reranker_model']}`",
        f"- Clause chunks: {env['chunk_size_chars']} characters; page chunks: {env['page_chunk_size_tokens']} tokens / {env['page_chunk_overlap_tokens']} overlap tokens",
        f"- Retrieval: candidate k={env['retrieval_candidate_k']}, final k={env['retrieval_final_k']}, RRF k={env['rrf_k']}; seed={env['random_seed']}",
        f"- Gemini model: `{env['gemini_model']}`", "",
        f"- Package versions: {', '.join(f'{name}={version}' for name, version in env.get('package_versions', {}).items())}", "",
        "## SHA-256 Deduplication", "",
        "Calls below are actual calls through the configured SentenceTransformer encoder, wrapped by `EmbeddingCounter`.", "",
        "| Input documents | Duplicate uploads | Unique contents | Calls without dedup | Calls with dedup | Reduction |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    if dedup:
        lines.append(f"| {dedup['n_documents']} | {dedup['duplicate_uploads']} | {dedup['unique_content_count']} | {dedup['calls_off']} | {dedup['calls_on']} | {dedup['percent_reduction']:.2f}% |")
        singletons = dedup["content_multiplicity"].get("1", dedup["content_multiplicity"].get(1, 0))
        duplicate_groups = dedup["content_multiplicity"].get("2", dedup["content_multiplicity"].get(2, 0))
        lines += ["", f"Composition: {singletons} contents appeared once; {duplicate_groups} contents appeared twice (an original upload plus an exact re-upload)."]
    else:
        lines.append("| Not measured | — | — | — | — | — |")
    lines += ["", "## PDF Sharding Latency", ""]
    if shard:
        lines += [
            f"Measured scope: {shard['measurement_scope']}. Worker implementation: {shard['worker_implementation']}. Source PDF: `{shard['pdf']}`.", "",
            "| Pages | Workers | Runs per mode | Single worker mean ± std dev (s) | Sharded mean ± std dev (s) | Improvement |",
            "|---:|---:|---:|---:|---:|---:|",
            f"| {shard['pages']} | {shard['workers']} | {shard['runs_per_mode']} | {shard['mean_sequential_seconds']:.3f} ± {shard['stddev_sequential_seconds']:.3f} | {shard['mean_sharded_seconds']:.3f} ± {shard['stddev_sharded_seconds']:.3f} | {shard['percent_improvement']:.2f}% |",
            "",
            "This is page extraction, chunking, and isolated Chroma embedding/indexing. Kafka dispatch and Celery worker orchestration are not in this measurement, so this number is not a Kafka/Celery end-to-end speedup.",
        ]
    else:
        lines.append(f"Not measured. {results.get('steps', {}).get('sharding', {}).get('reason', 'See results.json for status.')}")
    lines += ["", "## Retrieval Ablation", ""]
    if retrieval:
        lines += [
            f"Question set: {retrieval['question_count']} questions; {retrieval['answerable_question_count']} answerable questions. Hit@{retrieval['top_k']} and MRR@{retrieval['mrr_k']} exclude unanswerable questions. Latency is measured per query over {retrieval.get('runs_per_query', 1)} run(s).", "",
            "| Retriever | Hit@k | MRR@10 | Latency p50 (ms) | Latency p95 (ms) |",
            "|---|---:|---:|---:|---:|",
        ]
        for name, row in retrieval["results"].items():
            lines.append(f"| {name} | {row['hit_at_k']:.4f} | {row['mrr_at_10']:.4f} | {row['latency_ms_p50']:.3f} | {row['latency_ms_p95']:.3f} |")
    else:
        lines.append(f"Not measured. {results.get('steps', {}).get('retrieval', {}).get('reason', 'See results.json for status.')}")
    lines += ["", "## RAGAS Evaluation", ""]
    if ragas:
        lines += [
            f"Provider/model: {ragas['provider']} / `{ragas['judge_and_answer_model']}`. Scores average only successful per-question measurements; failures remain recorded and are not replaced with zero.", "",
            "| Metric | Mean | Scored questions | Eligible questions |",
            "|---|---:|---:|---:|",
        ]
        for name, row in ragas["metrics"].items():
            mean = f"{row['mean']:.4f}" if row["mean"] is not None else "Not measured"
            lines.append(f"| {name} | {mean} | {row['scored_questions']} ({row.get('coverage', 0):.1%}) | {row['eligible_questions']} |")
        lines += ["", f"Gemini response cache hits in this run: {ragas['cache']['cache_hits_this_run']}. Raw per-question outputs are in `ragas.json`."]
        lines.append(f"Answer generation scope: {ragas.get('answer_generation_scope', 'not recorded')}; production chat model: `{ragas.get('production_rag_chat_model', 'not recorded')}`.")
        if ragas.get("quota_exhausted"):
            retry_hours = (ragas.get("quota_retry_after_seconds") or 0) / 3600
            lines += ["", f"**Partial RAGAS run:** Gemini's free-tier daily limit of 20 Generate Content requests for this model was exhausted during question scoring. Only the reported scored-question count contributes to each mean; the remaining questions have no scores. The provider suggested retrying in approximately {retry_hours:.2f} hours. Increase the Gemini quota or rerun after the provider's retry window; successful answers and scores are cached."]
    else:
        lines.append(f"Not measured. {results.get('steps', {}).get('ragas', {}).get('reason', 'See results.json for status.')}")
    lines += ["", "## Pytest", ""]
    lines.append(f"Command: `{tests.get('command', 'not run')}`")
    lines.append(f"Result: {tests.get('passed', 0)} passed, {tests.get('failed', 0)} failed, {tests.get('errors', 0)} errors, {tests.get('skipped', 0)} skipped (exit code {tests.get('exit_code', 'unknown')}).")
    if tests.get("output_tail"):
        lines += ["", "```text", tests["output_tail"], "```"]
    lines += ["", "## Resume-safe claims", ""]
    claims = []
    if dedup:
        claims.append(f"SHA-256 dedup reduced measured embedding encoder invocations by {dedup['percent_reduction']:.2f}% on a seeded {dedup['n_documents']}-upload set with {dedup['duplicate_uploads']} exact re-uploads (counter wrapped `SentenceTransformer.encode`).")
    if shard:
        claims.append(f"A {shard['workers']}-process local shard worker pool changed measured {shard['pages']}-page extraction/chunking/indexing latency by {shard['percent_improvement']:.2f}% versus one process over {shard['runs_per_mode']} runs; this does not measure Kafka/Celery dispatch.")
    if tests and tests.get("exit_code") == 0:
        claims.append(f"The pytest run completed with {tests['passed']} passing tests and {tests['failed'] + tests['errors']} failures/errors.")
    lines.extend(f"- {claim}" for claim in claims)
    if retrieval:
        lines.append("- No retrieval or RAGAS quality score is presented as a resume-safe claim until the question set and clause mappings marked `needs human review` are reviewed.")
    if not claims:
        lines.append("No measured claims are available.")
    lines += ["", "## Limitations", "", "- The 40-question evaluation set is mapped to live clauses from the repository's rent and sale fixtures. Every question is marked `needs human review`; no human review was performed by this run.", "- The configured production RAGService uses Groq. Faithfulness and answer relevancy here use separate Gemini-generated evaluation answers, so they do not measure production chat responses.", "- RAGAS and retrieval scores are descriptive for this small fixture set and are not production-generalization estimates.", "- Kafka/Celery end-to-end timing is not claimed by the local process-pool benchmark.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-existing-measurements", action="store_true",
                        help="assemble the report from saved per-step JSON without rerunning benchmarks")
    parser.add_argument("--skip-tests", action="store_true",
                        help="reuse the previous test result when only refreshing the report")
    args = parser.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    output = {"generated_at": datetime.now(timezone.utc).isoformat(), "environment": environment(), "steps": {}}

    def execute(name, func):
        start = time.perf_counter()
        try:
            value = func()
            output[name] = value
            status = "partial" if name == "ragas" and value.get("quota_exhausted") else "measured"
            output["steps"][name] = {"status": status, "duration_seconds": time.perf_counter() - start}
        except Exception as exc:
            output["steps"][name] = {"status": "not_measured", "duration_seconds": time.perf_counter() - start,
                                     "reason": f"{type(exc).__name__}: {exc}"}
        write_json(RESULTS / "results.json", output)

    questions_path = ROOT / "eval" / "eval_questions.json"
    if args.reuse_existing_measurements:
        for step, filename in (("dedup", "dedup.json"), ("sharding", "sharding.json"),
                               ("retrieval", "retrieval.json"), ("ragas", "ragas.json")):
            path = RESULTS / filename
            if path.exists():
                value = json.loads(path.read_text(encoding="utf-8"))
                if step == "ragas" and value.get("question_count", 0) < 30:
                    output["steps"][step] = {"status": "not_measured", "reason": f"Existing RAGAS output contains only {value.get('question_count')} questions; at least 30 are required."}
                else:
                    output[step] = value
                    status = "partial" if step == "ragas" and value.get("quota_exhausted") else "measured"
                    output["steps"][step] = {"status": status, "source": str(path), "reused": True}
            else:
                output["steps"][step] = {"status": "not_measured", "reason": f"No existing output at {path}"}
    else:
        if not questions_path.exists():
            execute("question_set_build", lambda: __import__("eval.build_eval_questions", fromlist=["build"]).build())
            if "question_set_build" in output:
                write_json(questions_path, output.pop("question_set_build"))
        execute("dedup", lambda: dedup_benchmark.run())
        execute("sharding", lambda: sharding_benchmark.run(
            ROOT / "local_storage/legal-documents/documents/raw/5e0c7e4d-ec1e-4624-bda5-851ed3248dea.pdf"))
        if questions_path.exists():
            execute("retrieval", lambda: retrieval_benchmark.run(questions_path))
            execute("ragas", lambda: __import__("asyncio").run(ragas_benchmark.run(questions_path)))
        else:
            for step in ("retrieval", "ragas"):
                output["steps"][step] = {"status": "not_measured", "reason": "eval_questions.json is missing"}
    previous_results_path = RESULTS / "results.json"
    if args.skip_tests and previous_results_path.exists():
        previous = json.loads(previous_results_path.read_text(encoding="utf-8"))
        if previous.get("tests"):
            output["tests"] = previous["tests"]
            output["steps"]["tests"] = {"status": "measured", "reused": True}
        else:
            execute("tests", _run_test_suite)
    else:
        execute("tests", _run_test_suite)

    # Keep explicit failure/skip statuses for required measurements.
    for key in ("dedup", "sharding", "retrieval", "ragas", "tests"):
        output["steps"].setdefault(key, {"status": "not_measured", "reason": "step did not complete"})
    write_json(RESULTS / "results.json", output)
    (RESULTS / "REPORT.md").write_text(_report(output), encoding="utf-8")
    print(f"Report written to {RESULTS / 'REPORT.md'}")
    print(f"Results written to {RESULTS / 'results.json'}")
    for name, status in output["steps"].items():
        print(name, status["status"], status.get("reason", ""))


if __name__ == "__main__":
    main()
