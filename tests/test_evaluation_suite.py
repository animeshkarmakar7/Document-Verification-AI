from __future__ import annotations

import asyncio
from io import BytesIO
from types import SimpleNamespace

from fastapi import UploadFile
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.services.hash_service import HashService
from app.services.vector_store_service import VectorStoreService
from eval.dedup import embed_uploads, sha256
from eval.ragas_benchmark import is_daily_quota_error, provider_retry_after


def test_sha256_same_content_same_digest_and_different_content_differs():
    assert sha256(b"contract") == sha256(b"contract")
    assert sha256(b"contract") != sha256(b"another contract")


def test_hash_service_hashes_upload_and_rewinds_file():
    upload = UploadFile(filename="contract.txt", file=BytesIO(b"contract bytes"))
    digest = asyncio.run(HashService().calculate_sha256(upload))
    assert digest == sha256(b"contract bytes")
    assert asyncio.run(upload.read()) == b"contract bytes"


def test_dedup_gate_calls_embedding_only_for_unique_hashes():
    contents = [b"alpha", b"beta", b"alpha", b"gamma", b"beta"]
    off = []
    on = []
    embed_uploads(contents, lambda texts: off.append(texts), dedup=False)
    embed_uploads(contents, lambda texts: on.append(texts), dedup=True)
    assert len(off) == 5
    assert len(on) == 3


def test_chunking_obeys_limit_overlap_and_excludes_empty_chunks():
    service = VectorStoreService.__new__(VectorStoreService)
    service.text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1200,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", "; ", ", ", " "],
    )
    clause = SimpleNamespace(
        text="A binding obligation states the payment date and deadline. " * 45,
        source_start=0,
        source_end=2700,
        clause_id="doc-clause-1",
        document_id="doc",
        id="pk-1",
        heading="Payment",
    )
    chunks = service.chunk_clause(clause)
    assert len(chunks) >= 2
    assert all(chunk.text.strip() for chunk in chunks)
    assert all(len(chunk.text) <= 1200 for chunk in chunks)
    assert any(
        set(chunks[i].text.split()) & set(chunks[i + 1].text.split())
        for i in range(len(chunks) - 1)
    )


def test_empty_clause_produces_no_chunks():
    service = VectorStoreService.__new__(VectorStoreService)
    service.text_splitter = None
    clause = SimpleNamespace(text=" \n\n ")
    assert service.chunk_clause(clause) == []


def test_gemini_daily_quota_error_is_not_retried_and_retry_window_is_parsed():
    message = "Quota exceeded: per day limit; please retry in 16h58m6.7s."
    error = RuntimeError(message)
    assert is_daily_quota_error(error)
    assert provider_retry_after(error) == 16 * 3600 + 58 * 60 + 6.7
