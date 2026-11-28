"""只重建 Qdrant 向量，不动 PostgreSQL / Elasticsearch。

用法（容器内）：
    python -m app.jobs.reembed --scope core
    python -m app.jobs.reembed --scope core --recreate   # 换模型/维度时
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from sqlalchemy import select

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.db.models import Chunk, Document
from app.jobs.import_delivery import point_id
from app.services.embedding import get_embedder

BATCH = 256


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def collection_name() -> str:
    return f"{get_settings().es_index_prefix}_chunks"


def ensure_collection(client: QdrantClient, recreate: bool) -> None:
    name = collection_name()
    dim = get_settings().embedding_dim
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
        log(f"dropped collection {name}")
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )
        log(f"created collection {name} (dim={dim})")


def fetch_batch(session, after: str, limit: int, scope: str):
    stmt = (
        select(
            Chunk.chunk_id,
            Chunk.embed_text,
            Document.doc_id,
            Document.title_normalized,
            Document.url,
            Document.knowledge_pool,
            Document.visibility,
            Document.doc_type_refined,
            Document.authority_tier,
            Document.published_date,
            Document.audience,
            Document.is_latest_in_series,
            Document.series_id,
            Document.parent_doc_id,
        )
        .join(Document, Document.doc_id == Chunk.doc_id)
        .where(Chunk.chunk_id > after)
        .order_by(Chunk.chunk_id)
        .limit(limit)
    )
    if scope != "all":
        stmt = stmt.where(Document.knowledge_pool == scope)
    return list(session.execute(stmt))


def payload_of(row) -> dict:
    return {
        "chunk_id": row.chunk_id,
        "doc_id": row.doc_id,
        "title": row.title_normalized,
        "url": row.url,
        "knowledge_pool": row.knowledge_pool,
        "visibility": row.visibility,
        "doc_type_refined": row.doc_type_refined,
        "authority_tier": row.authority_tier,
        "published_date": row.published_date.isoformat() if row.published_date else None,
        "audience": row.audience,
        "is_latest_in_series": row.is_latest_in_series,
        "series_id": row.series_id,
        "parent_doc_id": row.parent_doc_id,
    }


def run(scope: str = "core", recreate: bool = False, limit: int = 0) -> dict:
    settings = get_settings()
    if settings.embedding_provider == "stub":
        raise SystemExit("EMBEDDING_PROVIDER 仍是 stub；接真实向量请设为 dashscope 并配置 key")

    qdrant = QdrantClient(url=settings.qdrant_url, timeout=120)
    ensure_collection(qdrant, recreate)
    embedder = get_embedder()
    name = collection_name()

    session = SessionLocal()
    done = 0
    started = time.time()
    after = ""
    try:
        while True:
            rows = fetch_batch(session, after, BATCH, scope)
            if not rows:
                break
            vectors = embedder.embed_many([row.embed_text for row in rows])
            points = [
                PointStruct(id=point_id(row.chunk_id), vector=vec, payload=payload_of(row))
                for row, vec in zip(rows, vectors, strict=True)
            ]
            qdrant.upsert(collection_name=name, points=points)
            done += len(rows)
            after = rows[-1].chunk_id
            if done % 10240 < BATCH:
                elapsed = time.time() - started
                rate = done / elapsed if elapsed else 0
                log(f"  vectors: {done} ({rate:.0f}/s, tokens={embedder.total_tokens})")
            if limit and done >= limit:
                break
    finally:
        session.close()
        embedder.close()

    elapsed = time.time() - started
    result = {
        "collection": name,
        "vectors": done,
        "tokens": embedder.total_tokens,
        "elapsed_s": round(elapsed, 1),
        "rate_per_s": round(done / elapsed, 1) if elapsed else 0,
    }
    log(f"done: {result}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="重建 Qdrant 向量")
    parser.add_argument(
        "--scope",
        default="core",
        choices=["core", "academic", "news_archive", "publicity", "all"],
    )
    parser.add_argument("--recreate", action="store_true", help="先删集合（换模型/维度时必须）")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    run(scope=args.scope, recreate=args.recreate, limit=args.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
