"""单条记录读取：正文、附件、父通知、版本链、出链。"""

from __future__ import annotations

from sqlalchemy import select

from app.api.schemas import (
    AttachmentInfo,
    RecordDetail,
    RecordRef,
    RecordRelations,
    SeriesInfo,
    SeriesMember,
)
from app.db.engine import SessionLocal
from app.db.models import DocAttachment, Document


def _ref(document: Document) -> RecordRef:
    return RecordRef(
        id=document.doc_id,
        title=document.title_normalized or document.title_raw,
        url=document.url,
        published_date=(
            document.published_date.isoformat() if document.published_date else None
        ),
    )


def is_orphan(doc_type: str, parent_doc_id: str | None) -> bool:
    """附件且没有父通知指针 → 孤儿，调用方需降级展示。"""
    return doc_type == "attachment" and not parent_doc_id


def _attachments(session, document: Document) -> list[AttachmentInfo]:
    rows = session.scalars(
        select(DocAttachment)
        .where(DocAttachment.parent_doc_id == document.doc_id)
        .order_by(DocAttachment.name)
    ).all()

    child_ids = [row.attachment_doc_id for row in rows if row.attachment_doc_id]
    children: dict[str, Document] = {}
    if child_ids:
        for child in session.scalars(
            select(Document).where(Document.doc_id.in_(child_ids))
        ).all():
            children[child.doc_id] = child

    attachments: list[AttachmentInfo] = []
    for row in rows:
        child = children.get(row.attachment_doc_id or "")
        attachments.append(
            AttachmentInfo(
                name=row.name,
                url=row.url,
                status=row.status,
                has_text=row.has_text,
                record_id=child.doc_id if child else None,
                title=(child.title_normalized or child.title_raw) if child else None,
                parse_status=child.parse_status if child else None,
            )
        )
    return attachments


def _relations(session, document: Document, allowed_visibility: tuple[str, ...]) -> RecordRelations:
    parent: RecordRef | None = None
    if document.parent_doc_id:
        parent_doc = session.get(Document, document.parent_doc_id)
        if parent_doc is not None and parent_doc.visibility in allowed_visibility:
            parent = _ref(parent_doc)

    series: SeriesInfo | None = None
    if document.series_id:
        members = session.scalars(
            select(Document).where(Document.series_id == document.series_id)
        ).all()
        ordered = sorted(
            members,
            key=lambda item: (item.published_date is None, item.published_date or "", item.doc_id),
        )
        series = SeriesInfo(
            series_id=document.series_id,
            size=len(ordered),
            latest_doc_id=document.latest_in_series_doc_id or "",
            members=[
                SeriesMember(
                    id=member.doc_id,
                    title=member.title_normalized or member.title_raw,
                    published_date=(
                        member.published_date.isoformat() if member.published_date else None
                    ),
                    is_latest=member.is_latest_in_series,
                )
                for member in ordered
            ],
        )

    outbound_ids = list((document.extra or {}).get("outbound_doc_ids") or [])
    outbound: list[RecordRef] = []
    if outbound_ids:
        for target in session.scalars(
            select(Document).where(
                Document.doc_id.in_(outbound_ids),
                Document.visibility.in_(allowed_visibility),
            )
        ).all():
            outbound.append(_ref(target))

    return RecordRelations(
        parent=parent,
        orphan=is_orphan(document.doc_type, document.parent_doc_id),
        series=series,
        latest_in_series_doc_id=document.latest_in_series_doc_id,
        outbound_doc_ids=outbound_ids,
        outbound=outbound,
    )


def get_record(doc_id: str, allowed_visibility: tuple[str, ...]) -> RecordDetail | None:
    """返回记录详情；不存在或不可见时返回 None（对外统一 404，避免泄露存在性）。"""
    session = SessionLocal()
    try:
        document = session.get(Document, doc_id)
        if document is None or document.visibility not in allowed_visibility:
            return None

        return RecordDetail(
            id=document.doc_id,
            title=document.title_normalized or document.title_raw,
            title_raw=document.title_raw,
            summary=document.summary,
            content=document.body_clean,
            url=document.url,
            published_date=(
                document.published_date.isoformat() if document.published_date else None
            ),
            knowledge_pool=document.knowledge_pool,
            doc_type=document.doc_type,
            doc_type_refined=document.doc_type_refined,
            authority_tier=document.authority_tier,
            visibility=document.visibility,
            source=document.source,
            host=document.host,
            audience=list(document.audience or []),
            topic_tags=list(document.topic_tags or []),
            key_facts=list(document.key_facts or []),
            parse_status=document.parse_status,
            content_hash=document.content_hash,
            attachments=_attachments(session, document),
            relations=_relations(session, document, allowed_visibility),
        )
    finally:
        session.close()
