"""文档与附件关系的数据访问。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DocAttachment, Document


def get_document(session: Session, doc_id: str) -> Document | None:
    return session.get(Document, doc_id)


def get_documents(session: Session, doc_ids: list[str]) -> dict[str, Document]:
    if not doc_ids:
        return {}
    rows = session.scalars(select(Document).where(Document.doc_id.in_(doc_ids))).all()
    return {row.doc_id: row for row in rows}


def list_series(session: Session, series_id: str) -> list[Document]:
    return list(session.scalars(select(Document).where(Document.series_id == series_id)).all())


def count_documents(session: Session) -> int:
    from sqlalchemy import func

    return int(session.scalar(select(func.count()).select_from(Document)) or 0)


def list_attachments(session: Session, parent_doc_id: str) -> list[DocAttachment]:
    return list(
        session.scalars(
            select(DocAttachment)
            .where(DocAttachment.parent_doc_id == parent_doc_id)
            .order_by(DocAttachment.name)
        ).all()
    )


def count_attachments(session: Session) -> int:
    from sqlalchemy import func

    return int(session.scalar(select(func.count()).select_from(DocAttachment)) or 0)
