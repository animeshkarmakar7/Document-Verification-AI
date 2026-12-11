from __future__ import annotations

import argparse
import concurrent.futures
import statistics
import tempfile
import time
import uuid
from pathlib import Path

from eval.common import ROOT, RESULTS, environment, seed_everything


def _extract_one(args):
    pdf_path, shard_index, page_start, page_end, document_id = args
    from app.models.ingestion import PageShardStatus
    from app.services.page_shard_processor import PageShardProcessor

    shard = PageShardStatus(
        document_id=document_id,
        job_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{document_id}-{shard_index}")),
        shard_index=shard_index,
        page_start=page_start,
        page_end=page_end,
        status="processing",
    )
    processor = PageShardProcessor.__new__(PageShardProcessor)
    return processor._extract_from_path(document_id, pdf_path, shard, "cpu")


def run(pdf: Path, pages: int = 50, workers: int = 4, runs: int = 3, seed: int = 42) -> dict:
    if runs < 3 or workers < 2 or pages < 1:
        raise ValueError("Use at least 3 runs, 2 workers, and 1 page")
    seed_everything(seed)
    from pypdf import PdfReader, PdfWriter
    from app.models.ingestion import PageShardStatus
    from app.services.page_shard_processor import PageShardProcessor
    from app.services.vector_store_service import VectorStoreService

    reader = PdfReader(str(pdf))
    if len(reader.pages) < pages:
        raise ValueError(f"PDF has {len(reader.pages)} pages; requested {pages}")
    with tempfile.TemporaryDirectory(prefix="legaldocai-sharding-", ignore_cleanup_errors=True) as work:
        pdf50 = Path(work) / "benchmark.pdf"
        writer = PdfWriter()
        for page in reader.pages[:pages]:
            writer.add_page(page)
        with pdf50.open("wb") as f:
            writer.write(f)
        shards = [(i, i * 10 + 1, min((i + 1) * 10, pages)) for i in range((pages + 9) // 10)]
        document_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, "LegalDocAi-shard-benchmark"))
        shard_args = [(str(pdf50), i, start, end, document_id) for i, start, end in shards]

        def measure(pool_size: int) -> list[float]:
            timings = []
            for run_no in range(runs):
                store_path = str(Path(work) / f"chroma-{pool_size}-{run_no}")
                store = VectorStoreService(persist_directory=store_path)
                start = time.perf_counter()
                if pool_size == 1:
                    extracted = [_extract_one(arg) for arg in shard_args]
                else:
                    with concurrent.futures.ProcessPoolExecutor(max_workers=pool_size) as pool:
                        extracted = list(pool.map(_extract_one, shard_args))
                all_chunks = [chunk for group in extracted for chunk in group]
                store.index_extracted_chunks(all_chunks)
                timings.append(time.perf_counter() - start)
                print(f"worker_pool={pool_size} run={run_no + 1}/{runs} elapsed={timings[-1]:.3f}s chunks={len(all_chunks)}", flush=True)
            return timings

        sequential = measure(1)
        sharded = measure(workers)
        seq_mean = statistics.mean(sequential)
        parallel_mean = statistics.mean(sharded)
        return {
            "pdf": str(pdf),
            "pages": pages,
            "shard_pages": 10,
            "workers": workers,
            "runs_per_mode": runs,
            "sequential_seconds": sequential,
            "sharded_seconds": sharded,
            "mean_sequential_seconds": seq_mean,
            "stddev_sequential_seconds": statistics.stdev(sequential),
            "mean_sharded_seconds": parallel_mean,
            "stddev_sharded_seconds": statistics.stdev(sharded),
            "percent_improvement": (seq_mean - parallel_mean) / seq_mean * 100 if seq_mean else None,
            "measurement_scope": "PDF page extraction + chunking + isolated Chroma indexing/embedding",
            "worker_implementation": "local ProcessPoolExecutor; Kafka/Celery dispatch is not included",
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", type=Path, default=ROOT / "local_storage/legal-documents/documents/raw/5e0c7e4d-ec1e-4624-bda5-851ed3248dea.pdf")
    parser.add_argument("--pages", type=int, default=50)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    result = run(args.pdf, args.pages, args.workers, args.runs)
    from eval.common import write_json

    write_json(RESULTS / "sharding.json", result)
    print(result)


if __name__ == "__main__":
    main()
