from __future__ import annotations

import argparse
import asyncio
import gc
import inspect
import json
import os
import random
import re
import sqlite3
import statistics
import time
from pathlib import Path

from eval.common import RESULTS, load_live_clauses, seed_everything, stable_key, write_json


class ResponseCache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS response_cache (cache_key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.db.commit()

    def get(self, key: str):
        row = self.db.execute("SELECT value FROM response_cache WHERE cache_key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, value):
        self.db.execute("INSERT OR REPLACE INTO response_cache(cache_key,value) VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))
        self.db.commit()


def is_daily_quota_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return (
        "per day" in message
        or "quota exceeded" in message
        or "daily quota" in message
        or "tokens per day" in message
        or "requests per day" in message
    )


def safe_provider_error(exc: Exception | str) -> str:
    return re.sub(r"org_[A-Za-z0-9_-]+", "[redacted org id]", str(exc))


def provider_retry_after(exc: Exception) -> float | None:
    message = str(exc)
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    for name in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        value = headers.get(name)
        if value:
            try:
                return max(0.0, float(value))
            except (TypeError, ValueError):
                pass
    match = re.search(r"(?:retry|try again) in (?:(\d+)h)?(?:(\d+)m)?([\d.]+)s", message, re.IGNORECASE)
    retry_seconds = None
    if match:
        hours, minutes, seconds = match.groups()
        retry_seconds = int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds)
    else:
        match = re.search(r"retryDelay[^\d]*(\d+(?:\.\d+)?)s", message, re.IGNORECASE)
        retry_seconds = float(match.group(1)) if match else None
    # Groq can advertise a short token-window reset even while the rolling TPM
    # window remains full. Wait out the minute window before retrying that call.
    if "tokens per minute" in message.lower() or "requests per minute" in message.lower():
        return max(retry_seconds or 0.0, 60.0)
    return retry_seconds


def groq_model() -> tuple[str, str]:
    from app.config.settings import settings

    key = os.getenv("GROQ_API_KEY") or settings.GROQ_API_KEY
    model = os.getenv("GROQ_MODEL") or settings.GROQ_MODEL
    if not key:
        raise RuntimeError("GROQ_API_KEY is required for RAGAS evaluation.")
    return key, model


async def call_with_retry(func, key: str, cache: ResponseCache, max_attempts: int = 6):
    cached = cache.get(key)
    if cached is not None:
        return cached, True
    last = None
    for attempt in range(max_attempts):
        try:
            if inspect.iscoroutinefunction(func):
                value = await asyncio.wait_for(func(), timeout=60)
            else:
                value = await asyncio.to_thread(func)
            cache.put(key, value)
            return value, False
        except Exception as exc:
            last = exc
            if is_daily_quota_error(exc):
                break
            if attempt + 1 >= max_attempts:
                break
            wait = max(min(2 ** attempt, 60), provider_retry_after(exc) or 0) + random.random()
            await asyncio.sleep(wait)
    raise RuntimeError(f"Groq/RAGAS call failed after {max_attempts} attempts: {last}") from last


async def run(dataset: Path, limit: int | None = None) -> dict:
    seed_everything()
    records = json.loads(dataset.read_text(encoding="utf-8"))
    if limit is not None:
        records = records[:limit]
    doc_ids = list(dict.fromkeys(r["document_id"] for r in records))
    clauses_by_doc, _ = load_live_clauses(doc_ids)
    from app.services.vector_store_service import VectorStoreService
    from evaluation.retrievers import RetrievalVariants

    key, model_name = groq_model()
    from openai import AsyncOpenAI
    from ragas.embeddings import HuggingFaceEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

    client = AsyncOpenAI(
        api_key=key,
        base_url="https://api.groq.com/openai/v1",
        timeout=60,
        max_retries=0,
    )
    judge_llm = llm_factory(model_name, provider="openai", client=client, temperature=0.0)
    embeddings = HuggingFaceEmbeddings(model=__import__("app.config.settings", fromlist=["settings"]).settings.EMBEDDING_MODEL)
    metrics = {
        "context_precision": ContextPrecision(llm=judge_llm),
        "context_recall": ContextRecall(llm=judge_llm),
        "faithfulness": Faithfulness(llm=judge_llm),
        "answer_relevancy": AnswerRelevancy(llm=judge_llm, embeddings=embeddings),
    }
    cache = ResponseCache(RESULTS / "groq_cache.sqlite3")
    values = {name: [] for name in metrics}
    result_rows = []
    cache_hits = 0
    quota_marker = cache.get("groq_daily_quota_block")
    quota_blocked = bool(quota_marker and quota_marker.get("blocked_until", 0) > time.time())

    def mark_quota(exc: Exception) -> None:
        delay = provider_retry_after(exc) or 86_400
        cache.put("groq_daily_quota_block", {
            "blocked_until": time.time() + delay,
            "retry_after_seconds": delay,
            "reason": safe_provider_error(exc)[:1500],
        })
    with __import__("tempfile").TemporaryDirectory(prefix="legaldocai-ragas-", ignore_cleanup_errors=True) as temp:
        store = VectorStoreService(persist_directory=temp)
        for doc_id, clauses in clauses_by_doc.items():
            store.index_document_clauses(doc_id, clauses, force=True)
        retrievers = RetrievalVariants(store)
        for index, record in enumerate(records, 1):
            clauses = clauses_by_doc[record["document_id"]]
            results = retrievers.hybrid_rrf(record["document_id"], record["question"], clauses, 5)
            contexts = [r.text for r in results if r.text.strip()]
            answer = ""
            scores = {name: None for name in metrics}
            errors = {}
            answerable = bool(record["answerable"] and record["relevant_clause_ids"] and contexts)
            if answerable:
                answer_prompt = (
                    "Answer the question using only the supplied source excerpts. If they do not support an answer, say so. "
                    "Return a concise answer.\nQUESTION: " + record["question"] + "\nSOURCES:\n" +
                    "\n\n---\n\n".join(contexts)
                )
                answer_key = stable_key({"kind": "groq_answer", "model": model_name, "prompt": answer_prompt})

                async def generate_answer():
                    response = await client.chat.completions.create(
                        model=model_name,
                        messages=[{"role": "user", "content": answer_prompt}],
                        temperature=0.0,
                    )
                    return response.choices[0].message.content or ""

                cached_answer = cache.get(answer_key)
                if quota_blocked and cached_answer is None:
                    errors["answer_generation"] = "Skipped: Groq daily quota is exhausted; no cached answer exists."
                elif cached_answer is not None:
                    answer = cached_answer
                    cache_hits += 1
                else:
                    try:
                        answer, hit = await call_with_retry(generate_answer, answer_key, cache)
                        cache_hits += int(hit)
                    except Exception as exc:
                        errors["answer_generation"] = f"{type(exc).__name__}: {safe_provider_error(exc)}"
                        quota_blocked = is_daily_quota_error(exc)
                        if quota_blocked:
                            mark_quota(exc)
                for metric_name, metric in metrics.items():
                    kwargs = {
                        "user_input": record["question"],
                    }
                    if metric_name in {"context_precision", "context_recall"}:
                        kwargs["reference"] = record["ground_truth_answer"]
                        kwargs["retrieved_contexts"] = contexts
                    elif metric_name == "faithfulness":
                        kwargs["response"] = answer
                        kwargs["retrieved_contexts"] = contexts
                    elif metric_name == "answer_relevancy":
                        kwargs["response"] = answer
                    cache_key = stable_key({
                        "kind": "ragas_metric", "provider": "groq", "metric": metric_name, "model": model_name,
                        "question": record["question"], "answer": answer, "contexts": contexts,
                        "reference": record["ground_truth_answer"],
                    })
                    if quota_blocked:
                        cached_score = cache.get(cache_key)
                        if cached_score is None:
                            errors[metric_name] = "Skipped: Groq daily quota is exhausted; no cached score exists."
                            continue
                        scores[metric_name] = float(cached_score)
                        values[metric_name].append(scores[metric_name])
                        cache_hits += 1
                        continue
                    if errors.get("answer_generation"):
                        errors.setdefault(metric_name, "Skipped: no answer was generated because Groq quota was exhausted.")
                        continue

                    async def score_one(metric=metric, kwargs=kwargs):
                        print(f"  scoring {metric_name} for {record['query_id']}", flush=True)
                        result = await metric.ascore(**kwargs)
                        value = getattr(result, "value", result)
                        return float(value)
                    try:
                        scores[metric_name], hit = await call_with_retry(score_one, cache_key, cache)
                        cache_hits += int(hit)
                        values[metric_name].append(scores[metric_name])
                    except Exception as exc:
                        errors[metric_name] = f"{type(exc).__name__}: {safe_provider_error(exc)}"
                        quota_blocked = is_daily_quota_error(exc)
                        if quota_blocked:
                            mark_quota(exc)
            result_rows.append({
                "query_id": record["query_id"], "question": record["question"],
                "document_id": record["document_id"], "answerable": record["answerable"],
                "answer": answer, "ground_truth_answer": record["ground_truth_answer"],
                "retrieved_contexts": contexts, "source_references": record["source_references"],
                **scores, "metric_errors": errors,
            })
            progress_path = RESULTS / f"{dataset.stem}_groq_progress.json"
            eligible_so_far = sum(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records[:index])
            write_json(progress_path, {
                "dataset": str(dataset), "status": "partial", "completed_questions": index,
                "question_count": len(records), "eligible_answerable_count": eligible_so_far,
                "provider": "Groq via its OpenAI-compatible API", "judge_and_answer_model": model_name,
                "metrics": {
                    name: {"mean": statistics.mean(value_list) if value_list else None,
                           "scored_questions": len(value_list), "eligible_questions": eligible_so_far,
                           "coverage": len(value_list) / eligible_so_far if eligible_so_far else None}
                    for name, value_list in values.items()
                },
                "per_question": result_rows,
            })
            print(f"[{index}/{len(records)}] {record['query_id']} scored={sum(v is not None for v in scores.values())}/4", flush=True)
        del retrievers
        del store
        gc.collect()
    await client.close()
    quota_errors = [
        str(error)
        for row in result_rows
        for error in row["metric_errors"].values()
        if is_daily_quota_error(Exception(str(error)))
    ]
    quota_after = cache.get("groq_daily_quota_block")
    summary = {
        "dataset": str(dataset), "question_count": len(records), "eligible_answerable_count": sum(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records),
        "provider": "Groq via its OpenAI-compatible API", "judge_and_answer_model": model_name,
        "answer_generation_scope": "Groq generated answers from retrieved contexts in the evaluation runner; this is not RAGService.chat output.",
        "production_rag_chat_model": model_name,
        "embedding_model": __import__("app.config.settings", fromlist=["settings"]).settings.EMBEDDING_MODEL,
        "retry_policy": {"max_attempts": 6, "request_timeout_seconds": 60, "backoff_seconds": "1,2,4,8,16 seconds plus <1 second jitter; 60 second cap; provider retry-after honored"},
        "cache": {"path": str(RESULTS / "groq_cache.sqlite3"), "cache_hits_this_run": cache_hits},
        "quota_exhausted": bool(quota_blocked or quota_errors),
        "quota_error": safe_provider_error((quota_after or {}).get("reason") or (quota_errors[0][:1200] if quota_errors else None)) if (quota_after or {}).get("reason") or quota_errors else None,
        "quota_retry_after_seconds": (quota_after or {}).get("retry_after_seconds"),
        "metrics": {
            name: {"mean": statistics.mean(scores) if scores else None,
                  "scored_questions": len(scores), "eligible_questions": sum(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records),
                  "coverage": len(scores) / sum(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records) if any(bool(r["answerable"] and r["relevant_clause_ids"]) for r in records) else None}
            for name, scores in values.items()
        },
        "per_question": result_rows,
    }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path(__file__).with_name("eval_questions.json"))
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = asyncio.run(run(args.dataset, args.limit))
    write_json(RESULTS / "ragas.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "per_question"}, indent=2))


if __name__ == "__main__":
    main()
