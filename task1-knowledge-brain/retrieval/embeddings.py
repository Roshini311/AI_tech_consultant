"""Pluggable text embeddings (deterministic local feature-hashing dense vectors + optional API providers)."""

import hashlib
import math
import re
from typing import Sequence
import httpx
import numpy as np

from app.config import get_settings

DEFAULT_LOCAL_DIM = 384
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def _hash_feature(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "little")
    bucket = val % dim
    sign = 1.0 if ((val >> 32) & 1) == 0 else -1.0
    return bucket, sign


def local_dense_embedding(text: str, dim: int = DEFAULT_LOCAL_DIM) -> list[float]:
    """
    Deterministic, incremental-safe local dense embedding via signed feature hashing
    over word unigrams, bigrams, and character 4-grams, L2-normalized.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec.tolist()

    # Word unigrams (weight 1.5) & bigrams (weight 1.0)
    for i, tok in enumerate(tokens):
        b, s = _hash_feature(f"w:{tok}", dim)
        vec[b] += 1.5 * s
        if i + 1 < len(tokens):
            b2, s2 = _hash_feature(f"bg:{tok}_{tokens[i+1]}", dim)
            vec[b2] += 1.0 * s2
        # Character 4-grams for morphological tolerance (e.g., configure / configuration)
        if len(tok) >= 4:
            for j in range(len(tok) - 3):
                b3, s3 = _hash_feature(f"c4:{tok[j:j+4]}", dim)
                vec[b3] += 0.45 * s3

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return [round(float(x), 6) for x in vec]


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Generate embeddings using configured EMBEDDING_PROVIDER with safe local fallback."""
    settings = get_settings()
    provider = settings.embedding_provider.lower().strip()

    if provider == "openai" and settings.openai_api_key:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={"model": settings.embedding_model or "text-embedding-3-small", "input": list(texts)},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            return [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]

    if provider == "voyage" and settings.voyage_api_key:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.voyageai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
                json={"model": settings.embedding_model or "voyage-3-lite", "input": list(texts)},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            return [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]

    return [local_dense_embedding(t) for t in texts]


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)
