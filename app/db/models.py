from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.engine import Base


class Document(Base):
    """记录主表：只放检索/过滤/展示必需的列，其余进 extra。"""

    __tablename__ = "documents"

    doc_id: Mapped[str] = mapped_column(Text, primary_key=True)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type_refined: Mapped[str] = mapped_column(Text, nullable=False)
    title_raw: Mapped[str] = mapped_column(Text, nullable=False)
    title_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    body_clean: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    org_group: Mapped[str | None] = mapped_column(Text)
    authority_tier: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    knowledge_pool: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(Text, nullable=False)
    published_date: Mapped[date | None] = mapped_column(Date)
    audience: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    key_facts: Mapped[list] = mapped_column(JSONB, server_default="[]")
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    parent_doc_id: Mapped[str | None] = mapped_column(Text)
    series_id: Mapped[str | None] = mapped_column(Text)
    is_latest_in_series: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    latest_in_series_doc_id: Mapped[str | None] = mapped_column(Text)
    parse_status: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_documents_pool_visibility", "knowledge_pool", "visibility"),
        Index("ix_documents_content_hash", "content_hash"),
        Index("ix_documents_series", "series_id"),
    )


class Chunk(Base):
    """切块主表：用于重建 ES / Qdrant 索引，不承担在线检索。"""

    __tablename__ = "chunks"

    chunk_id: Mapped[str] = mapped_column(Text, primary_key=True)
    doc_id: Mapped[str] = mapped_column(
        Text, ForeignKey("documents.doc_id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_total: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    section_heading: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embed_text: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int | None] = mapped_column(Integer)
    char_end: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (Index("ix_chunks_doc", "doc_id"),)


class DocAttachment(Base):
    """父通知 → 附件关系；attachment_doc_id 为空表示原件未入库。"""

    __tablename__ = "doc_attachments"

    parent_doc_id: Mapped[str] = mapped_column(Text, primary_key=True)
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    attachment_doc_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    has_text: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (Index("ix_doc_attachments_child", "attachment_doc_id"),)


class ImportRun(Base):
    __tablename__ = "import_runs"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    generation: Mapped[str] = mapped_column(Text, nullable=False)
    source_manifest_sha: Mapped[str | None] = mapped_column(Text)
    documents_count: Mapped[int | None] = mapped_column(Integer)
    chunks_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # running|verified|failed
    detail: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobRun(Base):
    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
