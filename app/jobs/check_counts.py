"""一致性检查：PG / ES / Qdrant 三方计数。

用法（容器内）：
    python -m app.jobs.check_counts --scope core
"""

from __future__ import annotations

import argparse
import sys

from elasticsearch import Elasticsearch
from qdrant_client import QdrantClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.db.models import Chunk, DocAttachment, Document, ImportRun


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查三方计数一致性")
    parser.add_argument("--scope", default="core")
    args = parser.parse_args(argv)

    settings = get_settings()
    index = f"{settings.es_index_prefix}_chunks"
    collection = f"{settings.es_index_prefix}_chunks"

    session = SessionLocal()
    try:
        docs = session.scalar(select(func.count()).select_from(Document)) or 0
        attachments = session.scalar(select(func.count()).select_from(DocAttachment)) or 0
        chunks = session.scalar(select(func.count()).select_from(Chunk)) or 0
        run = session.get(ImportRun, f"{_release_run()}#{args.scope}")
    finally:
        session.close()

    es = Elasticsearch(settings.es_url, request_timeout=30)
    try:
        es_count = es.count(index=index)["count"]
    except Exception:  # noqa: BLE001
        es_count = -1

    qdrant = QdrantClient(url=settings.qdrant_url, timeout=30)
    try:
        qdrant_count = qdrant.count(collection_name=collection).count
    except Exception:  # noqa: BLE001
        qdrant_count = -1

    print(f"scope={args.scope}")
    print(f"  postgres documents={docs} attachments={attachments} chunks={chunks}")
    print(f"  elasticsearch chunks={es_count}")
    print(f"  qdrant points={qdrant_count}")
    if run:
        print(
            f"  import_run={run.run_id} status={run.status} "
            f"documents={run.documents_count} chunks={run.chunks_count}"
        )

    if es_count != chunks or qdrant_count != chunks:
        print("MISMATCH: PG / ES / Qdrant 计数不一致")
        return 1
    print("OK: 三方计数一致")
    return 0


def _release_run() -> str:
    from app.services.delivery import latest_payload

    payload = latest_payload() or {}
    return payload.get("run_id", "unknown")


if __name__ == "__main__":
    sys.exit(main())
