from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class EmbeddingCounter:
    """Transparent wrapper that counts actual calls to the encoder's encode()."""

    encoder: Any
    calls: int = 0

    def encode(self, texts, **kwargs):
        self.calls += 1
        return self.encoder.encode(texts, **kwargs)


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def embed_uploads(contents: list[bytes], encode: Callable[[list[str]], Any], dedup: bool) -> int:
    seen: set[str] = set()
    for content in contents:
        digest = sha256(content)
        if dedup and digest in seen:
            continue
        seen.add(digest)
        encode([content.decode("utf-8")])
    return len(seen) if dedup else len(contents)
