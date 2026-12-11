from __future__ import annotations

import argparse
import random
from collections import Counter
from pathlib import Path

from eval.common import RESULTS, environment, seed_everything, write_json
from eval.dedup import EmbeddingCounter, embed_uploads


def run(n: int = 20, duplicate_count: int = 5, seed: int = 42) -> dict:
    if n < 1 or not 0 <= duplicate_count < n:
        raise ValueError("Require n >= 1 and 0 <= duplicate_count < n")
    seed_everything(seed)
    from app.services.vector_store_service import VectorStoreService

    service = VectorStoreService(persist_directory=str(RESULTS / "dedup-chroma"))
    encoder = service._get_encoder()
    counted = EmbeddingCounter(encoder)
    rng = random.Random(seed)
    unique_count = n - duplicate_count
    contents = [
        (f"Evaluation document {i}. " + " unique legal terms " + str(rng.random())).encode()
        for i in range(unique_count)
    ]
    # Re-uploads are byte-for-byte exact duplicates of the first documents.
    contents.extend(contents[i % unique_count] for i in range(duplicate_count))
    composition = Counter(__import__("hashlib").sha256(item).hexdigest() for item in contents)

    counted.calls = 0
    embed_uploads(contents, lambda batch: counted.encode(batch, show_progress_bar=False), dedup=False)
    calls_off = counted.calls
    counted.calls = 0
    embed_uploads(contents, lambda batch: counted.encode(batch, show_progress_bar=False), dedup=True)
    calls_on = counted.calls
    reduction = (calls_off - calls_on) / calls_off * 100 if calls_off else 0.0
    return {
        "n_documents": n,
        "duplicate_uploads": duplicate_count,
        "unique_content_count": len(composition),
        "content_multiplicity": dict(sorted(Counter(composition.values()).items())),
        "calls_off": calls_off,
        "calls_on": calls_on,
        "percent_reduction": reduction,
        "measurement": "actual SentenceTransformer.encode invocations counted by EmbeddingCounter",
        "seed": seed,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--duplicates", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    result = run(args.n, args.duplicates, args.seed)
    write_json(RESULTS / "dedup.json", result)
    print(result)


if __name__ == "__main__":
    main()
