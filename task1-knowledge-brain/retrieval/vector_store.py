"""Persistent vector + BM25 hybrid retrieval store with update/delete and strategy comparison."""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Literal, Optional
import numpy as np
from rank_bm25 import BM25Okapi

from app.database import get_connection
from .embeddings import embed_texts, local_dense_embedding, tokenize

logger = logging.getLogger("task1.retrieval.vector_store")

SearchMode = Literal["semantic", "keyword", "hybrid"]


async def upsert_article_chunks(
    article_id: str,
    chunks: list[dict[str, Any]],
    db_path: Optional[str] = None,
) -> int:
    """Replace all vectors/chunks for an article atomically (supports updating & deleting outdated vectors)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)
    try:
        conn.execute("DELETE FROM chunks WHERE article_id = ?", (article_id,))
        if not chunks:
            conn.commit()
            return 0

        embeddings = await embed_texts([c["content"] for c in chunks])
        for chunk, emb in zip(chunks, embeddings):
            conn.execute(
                """
                INSERT INTO chunks
                (id, article_id, chunk_index, section_heading, content, token_estimate,
                 image_ids_json, metadata_json, embedding_json, embedding_dim, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk["id"],
                    article_id,
                    chunk["chunk_index"],
                    chunk["section_heading"],
                    chunk["content"],
                    chunk["token_estimate"],
                    json.dumps(chunk.get("image_ids") or []),
                    json.dumps(chunk.get("metadata") or {}),
                    json.dumps(emb),
                    len(emb),
                    now_iso,
                ),
            )
        conn.commit()
        return len(chunks)
    finally:
        conn.close()


def delete_article_vectors(article_id: str, db_path: Optional[str] = None) -> int:
    """Delete outdated vectors when an article is removed or deactivated."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM chunks WHERE article_id = ?", (article_id,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def _load_searchable_records(db_path: Optional[str] = None) -> list[dict[str, Any]]:
    """Load active article chunks and approved expert knowledge records."""
    conn = get_connection(db_path)
    records: list[dict[str, Any]] = []
    try:
        rows = conn.execute(
            """
            SELECT c.id, c.article_id, c.section_heading, c.content, c.metadata_json, c.embedding_json
            FROM chunks c
            JOIN articles a ON a.id = c.article_id
            WHERE a.status = 'active'
            """
        ).fetchall()
        for r in rows:
            meta = json.loads(r["metadata_json"] or "{}")
            emb = json.loads(r["embedding_json"] or "[]")
            records.append({
                "chunk_id": r["id"],
                "article_id": r["article_id"],
                "article_title": meta.get("article_title", ""),
                "article_url": meta.get("article_url", ""),
                "section_heading": r["section_heading"],
                "content": r["content"],
                "image_refs": meta.get("image_refs", []),
                "embedding": emb,
                "source_type": "documentation",
            })

        # Also include approved human expert escalation responses (explicitly marked as versioned expert records)
        expert_rows = conn.execute(
            """
            SELECT id, escalation_id, question, approved_answer, scope_note, reviewer_name, version
            FROM expert_knowledge
            WHERE active = 1
            """
        ).fetchall()
        for er in expert_rows:
            content = (
                f"[Approved Expert Knowledge v{er['version']} | Reviewer: {er['reviewer_name']}]\n"
                f"Scope Note: {er['scope_note']}\n"
                f"Question: {er['question']}\n"
                f"Approved Answer: {er['approved_answer']}"
            )
            records.append({
                "chunk_id": f"expert_{er['id']}",
                "article_id": er["id"],
                "article_title": f"Expert Resolution (v{er['version']}): {er['question'][:60]}",
                "article_url": f"internal://expert-knowledge/{er['id']}",
                "section_heading": "Human Expert Resolution",
                "content": content,
                "image_refs": [],
                "embedding": local_dense_embedding(content),
                "source_type": "expert_knowledge",
            })
    finally:
        conn.close()

    return records


def search_chunks(
    query: str,
    *,
    top_k: int = 5,
    mode: SearchMode = "hybrid",
    db_path: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Search indexed chunks using semantic similarity, BM25 keyword search, or hybrid RRF fusion.
    Returns ranked evidence records with component scores.
    """
    records = _load_searchable_records(db_path)
    if not records or not query.strip():
        return []

    query_tokens = tokenize(query)
    query_vec = np.asarray(local_dense_embedding(query), dtype=np.float32)
    q_norm = float(np.linalg.norm(query_vec))

    # 1. Semantic cosine scores
    sem_scores: list[float] = []
    for rec in records:
        emb = rec["embedding"]
        if emb and len(emb) == len(query_vec) and q_norm > 0:
            v = np.asarray(emb, dtype=np.float32)
            vn = float(np.linalg.norm(v))
            sem_scores.append(float(np.dot(query_vec, v) / (q_norm * vn)) if vn > 0 else 0.0)
        else:
            sem_scores.append(0.0)

    # 2. BM25 keyword scores (with token-overlap fallback when small corpus collapses BM25 IDF)
    corpus_tokens = [tokenize(f"{r['article_title']} {r['section_heading']} {r['content']}") for r in records]
    bm25 = BM25Okapi(corpus_tokens)
    raw_bm25 = bm25.get_scores(query_tokens) if query_tokens else np.zeros(len(records))
    max_bm25 = float(np.max(raw_bm25)) if len(raw_bm25) else 0.0
    q_token_set = set(query_tokens)
    if max_bm25 > 0:
        bm25_norm = [float(s / max_bm25) for s in raw_bm25]
    else:
        bm25_norm = [
            (len(q_token_set & set(doc_toks)) / max(len(q_token_set), 1)) if q_token_set else 0.0
            for doc_toks in corpus_tokens
        ]
        raw_bm25 = np.asarray(bm25_norm, dtype=np.float32)

    # Rank orders for RRF (Reciprocal Rank Fusion)
    sem_order = np.argsort(-np.asarray(sem_scores))
    bm25_order = np.argsort(-np.asarray(raw_bm25))

    sem_rank = {int(idx): rank + 1 for rank, idx in enumerate(sem_order)}
    bm25_rank = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order)}

    scored: list[dict[str, Any]] = []
    rrf_k = 60.0

    for idx, rec in enumerate(records):
        s_score = sem_scores[idx]
        k_score = bm25_norm[idx]
        title_tokens = set(tokenize(f"{rec['article_title']} {rec['section_heading']}"))
        title_overlap = len(q_token_set & title_tokens) / max(len(q_token_set), 1)

        if mode == "semantic":
            final_score = s_score
        elif mode == "keyword":
            final_score = k_score
        else:
            # Hybrid: combine normalized cosine + BM25 + RRF rank stability + title overlap
            rrf = (1.0 / (rrf_k + sem_rank[idx])) + (1.0 / (rrf_k + bm25_rank[idx]))
            final_score = (0.45 * max(s_score, 0.0)) + (0.35 * k_score) + (0.20 * (rrf * 30.0)) + (0.10 * title_overlap)

        scored.append({
            "chunk_id": rec["chunk_id"],
            "article_id": rec["article_id"],
            "article_title": rec["article_title"],
            "article_url": rec["article_url"],
            "section_heading": rec["section_heading"],
            "content": rec["content"],
            "image_refs": rec["image_refs"],
            "source_type": rec["source_type"],
            "score": round(float(final_score), 4),
            "semantic_score": round(float(s_score), 4),
            "keyword_score": round(float(k_score), 4),
        })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def compare_retrieval_strategies(
    benchmark_cases: list[dict[str, Any]],
    *,
    top_k: int = 3,
    db_path: Optional[str] = None,
) -> dict[str, Any]:
    """Compare semantic vs keyword vs hybrid retrieval using Hit@K and MRR."""
    summary: dict[str, dict[str, float]] = {}
    for mode in ("semantic", "keyword", "hybrid"):
        hits = 0
        mrr_sum = 0.0
        for case in benchmark_cases:
            results = search_chunks(case["query"], top_k=top_k, mode=mode, db_path=db_path)
            expected_kw = case["expected_keyword"].lower()
            rank_found = 0
            for idx, r in enumerate(results, start=1):
                haystack = f"{r['article_title']} {r['content']}".lower()
                if expected_kw in haystack:
                    rank_found = idx
                    break
            if rank_found > 0:
                hits += 1
                mrr_sum += 1.0 / rank_found
        total = max(len(benchmark_cases), 1)
        summary[mode] = {
            f"hit_at_{top_k}": round(hits / total, 4),
            "mrr": round(mrr_sum / total, 4),
        }
    return summary
