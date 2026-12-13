from __future__ import annotations

import base64
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
RESULTS = ROOT / "eval" / "results"
sys.path.insert(0, str(BACKEND))


def seed_everything(seed: int = 42) -> None:
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except ImportError:
        pass
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def environment() -> dict[str, Any]:
    from dotenv import dotenv_values
    from app.config.settings import settings

    gpu = None
    cuda_available = False
    try:
        import torch

        cuda_available = torch.cuda.is_available()
        if cuda_available:
            gpu = torch.cuda.get_device_name(0)
    except ImportError:
        pass
    cpu_model = platform.processor() or platform.machine()
    physical_gpus = []
    if os.name == "nt":
        hardware_script = (
            "$c=(Get-CimInstance Win32_Processor | ForEach-Object Name) -join '; '; "
            "$g=(Get-CimInstance Win32_VideoController | ForEach-Object Name) -join '; '; "
            "[pscustomobject]@{cpu=$c;gpu=$g} | ConvertTo-Json -Compress"
        )
        try:
            measured = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", hardware_script],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            )
            info = json.loads(measured.stdout) if measured.returncode == 0 else {}
            cpu_model = (info.get("cpu") or cpu_model).strip()
            physical_gpus = [name.strip() for name in (info.get("gpu") or "").split(";") if name.strip()]
            if gpu is None and physical_gpus:
                gpu = "; ".join(physical_gpus) + " (PyTorch CUDA unavailable)"
        except Exception:
            pass
    def package_version(name: str) -> str:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return "not installed"
    ram_gb = None
    try:
        import psutil

        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 2)
    except ImportError:
        if os.name == "nt":
            import ctypes

            class _MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                ram_gb = round(status.ullTotalPhys / (1024 ** 3), 2)
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": cpu_model,
        "cpu_count": os.cpu_count(),
        "ram_gb": ram_gb,
        "gpu": gpu,
        "physical_gpus": physical_gpus,
        "pytorch_cuda_available": cuda_available,
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_query_instruction": settings.EMBEDDING_QUERY_INSTRUCTION,
        "reranker_model": settings.RERANKER_MODEL,
        "chunk_size_chars": 1200,
        "page_chunk_size_tokens": 900,
        "page_chunk_overlap_tokens": 120,
        "retrieval_candidate_k": settings.RETRIEVAL_CANDIDATE_K,
        "retrieval_final_k": settings.RETRIEVAL_FINAL_K,
        "rrf_k": settings.RRF_K,
        "random_seed": 42,
        "evaluation_llm_model": os.getenv("GROQ_MODEL") or dotenv_values(BACKEND / ".env").get("GROQ_MODEL") or "not configured",
        "package_versions": {
            name: package_version(name)
            for name in ("torch", "sentence-transformers", "chromadb", "ragas", "pytest", "google-genai", "openai", "pytesseract")
        },
    }


def stable_key(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def fetch_live_clause_rows() -> list[dict[str, Any]]:
    """Fetch the DB snapshot through the running Compose backend, which owns DB networking."""
    script = """
import json, logging
from app.database.database import SessionLocal, engine
from app.models.clause import Clause
from sqlalchemy import select
engine.echo = False
logging.getLogger('sqlalchemy.engine').disabled = True
db = SessionLocal()
try:
 rows = db.scalars(select(Clause).order_by(Clause.document_id, Clause.order_index)).all()
 data = json.dumps([{'document_id': r.document_id, 'clause_id': r.clause_id, 'order_index': r.order_index, 'heading': r.heading, 'text': r.text, 'source_start': r.source_start, 'source_end': r.source_end, 'id': r.id} for r in rows], ensure_ascii=False).encode('utf-8')
 print('EVAL_CLAUSES_BASE64=' + __import__('base64').b64encode(data).decode('ascii'))
finally:
 db.close()
"""
    command = ["docker", "compose", "-f", str(ROOT / "backend" / "docker-compose.yml"),
               "exec", "-T", "backend", "python", "-c", script]
    process = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if process.returncode:
        raise RuntimeError(
            "Could not load evaluation clauses from PostgreSQL. Start the repo's Docker Compose stack "
            f"or configure a host DATABASE_URL. Docker output: {process.stderr[-1200:]}"
        )
    payload = next((line.partition("=")[2] for line in reversed(process.stdout.splitlines()) if line.startswith("EVAL_CLAUSES_BASE64=")), None)
    if payload is None:
        raise RuntimeError("Docker database query returned no JSON clause data.")
    return json.loads(base64.b64decode(payload).decode("utf-8"))


def load_live_clauses(document_ids: list[str]) -> tuple[dict[str, list[Any]], dict[str, str]]:
    """Load current clauses; Docker is used because Compose does not publish Postgres."""
    from app.models.clause import Clause
    from app.config.settings import settings

    try:
        from app.database.database import SessionLocal

        db = SessionLocal()
        try:
            from app.repositories.clause_repository import ClauseRepository

            rows = {doc_id: ClauseRepository(db).list_by_document(doc_id) for doc_id in document_ids}
            if all(rows.values()):
                return rows, {doc_id: doc_id for doc_id in document_ids}
        finally:
            db.close()
    except Exception:
        pass

    raw_rows = fetch_live_clause_rows()
    grouped = {doc_id: [r for r in raw_rows if r["document_id"] == doc_id] for doc_id in document_ids}
    missing = [doc_id for doc_id, clauses in grouped.items() if not clauses]
    if missing:
        raise RuntimeError(f"No live clauses found for evaluation document IDs: {missing}")
    return {doc_id: [Clause(**r) for r in clauses] for doc_id, clauses in grouped.items()}, {
        doc_id: doc_id for doc_id in document_ids
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
