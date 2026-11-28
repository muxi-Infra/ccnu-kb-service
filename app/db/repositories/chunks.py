"""切块数据访问（供检索与向量重建使用）。"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document


def count_chunks(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(Chunk)) or 0)


def fetch_chunk_batch(session: Session, after: str, limit: int, pool: str | None = None) -> list:
    """按键集分页读取切块及其文档元数据（避免 OFFSET 深翻页）。"""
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
    if pool and pool != "all":
        stmt = stmt.where(Document.knowledge_pool == pool)
    return list(session.execute(stmt))
