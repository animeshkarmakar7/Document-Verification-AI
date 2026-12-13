from __future__ import annotations
import asyncio
import json
from pathlib import Path

from eval.common import RESULTS, write_json
from eval.ragas_benchmark import run

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "eval" / "golden_ragas.json"
OUTPUT = RESULTS / "golden_ragas_groq.json"
MAX_QUOTA_WINDOWS = 5

async def main() -> None:
    last = None
    for round_no in range(1, MAX_QUOTA_WINDOWS + 1):
        print(f"RAGAS Groq pass {round_no}/{MAX_QUOTA_WINDOWS}", flush=True)
        result = await run(DATASET)
        write_json(OUTPUT, result)
        last = result
        metrics = result["metrics"]
        complete = all(m["scored_questions"] >= m["eligible_questions"] for m in metrics.values())
        print(json.dumps({"complete": complete, "metrics": metrics,
                          "quota_exhausted": result["quota_exhausted"],
                          "retry_after_seconds": result.get("quota_retry_after_seconds")}, indent=2), flush=True)
        if complete:
            break
        if not result["quota_exhausted"]:
            print("Stopping: incomplete scores without a provider quota retry window.", flush=True)
            break
        delay = max(10, int(result.get("quota_retry_after_seconds") or 60) + 5)
        print(f"Waiting {delay} seconds for the Groq quota window; completed scores are cached.", flush=True)
        await asyncio.sleep(delay)
    if last is None:
        raise RuntimeError("No RAGAS pass completed.")

if __name__ == "__main__":
    asyncio.run(main())
