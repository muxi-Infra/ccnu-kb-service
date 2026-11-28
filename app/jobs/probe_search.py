"""语义检索冒烟：把 query 向量化后查 Qdrant，打印 Top-K。

用法：
    python -m app.jobs.probe_search --query "跨学院转专业怎么申请" --limit 5
"""

from __future__ import annotations

import argparse
import sys

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny

from app.core.config import get_settings
from app.services.embedding import get_embedder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Qdrant 语义检索冒烟")
    parser.add_argument("--query", required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--pool", default="core")
    args = parser.parse_args(argv)

    settings = get_settings()
    embedder = get_embedder()
    vector = embedder.embed_many([args.query])[0]
    embedder.close()

    client = QdrantClient(url=settings.qdrant_url, timeout=30)
    hits = client.search(
        collection_name=f"{settings.es_index_prefix}_chunks",
        query_vector=vector,
        limit=args.limit,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="visibility",
                    match=MatchAny(any=list(settings.allowed_visibility)),
                ),
                FieldCondition(key="knowledge_pool", match=MatchAny(any=[args.pool])),
            ]
        ),
        with_payload=True,
    )

    print(f"query={args.query!r} pool={args.pool} hits={len(hits)}")
    for rank, hit in enumerate(hits, 1):
        payload = hit.payload or {}
        print(
            f"  {rank}. score={hit.score:.3f} doc={payload.get('doc_id')} "
            f"pool={payload.get('knowledge_pool')} vis={payload.get('visibility')}"
        )
        print(f"     {payload.get('title', '')[:60]}")
        print(f"     {payload.get('url', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
