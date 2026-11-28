"""导入交付包：PostgreSQL + Elasticsearch + Qdrant。

用法（容器内）：
    python -m app.jobs.import_delivery --scope core
    python -m app.jobs.import_delivery --scope core --limit 1000   # 冒烟
    python -m app.jobs.import_delivery --scope all

幂等：所有写入都按主键 upsert；重复执行不会产生重复数据。
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.engine import SessionLocal
from app.db.models import Chunk, DocAttachment, Document, ImportRun
from app.services.delivery import latest_payload, resolve_delivery_dir
from app.services.embedding import get_embedder
from app.settings import get_settings

DOC_BATCH = 500
CHUNK_BATCH = 512
ATTACH_BATCH = 1000


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def _none(value):
    return value if value not in ("", None) else None


def _date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _sanitize(value):
    """PostgreSQL 文本字段不允许 NUL(0x00)，递归清洗字符串。"""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize(item) for key, item in value.items()}
    return value


def doc_row(raw: dict) -> dict:
    extra = {
        key: raw.get(key)
        for key in (
            "title_clean",
            "published_raw",
            "cleaned_chars",
            "org_group",
            "quality_decision",
            "quality_flags",
            "semantic_type",
            "temporal_type",
            "series_size",
            "parent_title",
            "parent_url",
            "file_kind",
            "merged_part_urls",
            "outbound_doc_ids",
            "pool_review_suggestion",
            "m2_guardrail_flags",
            "date_repair_source",
            "title_repair_source",
            "needs_llm_title",
        )
        if key in raw
    }
    return _sanitize(
        {
            "doc_id": raw["doc_id"],
            "doc_type": raw["doc_type"],
        "doc_type_refined": raw.get("doc_type_refined") or raw["doc_type"],
        "title_raw": raw.get("title_raw") or raw.get("title_normalized") or "",
        "title_normalized": raw.get("title_normalized") or raw.get("title_raw") or "",
        "summary": raw.get("summary") or "",
        "body_clean": raw.get("body_clean") or "",
        "url": raw.get("url") or "",
        "host": raw.get("host") or "",
        "source": raw.get("source") or "",
        "org_group": _none(raw.get("org_group")),
        "authority_tier": int(raw.get("authority_tier") or 3),
        "knowledge_pool": raw.get("knowledge_pool") or "news_archive",
        "visibility": raw.get("visibility") or "public",
        "published_date": _date(raw.get("published_date")),
        "audience": raw.get("audience") or [],
        "topic_tags": raw.get("topic_tags") or [],
        "key_facts": raw.get("key_facts") or [],
        "content_hash": raw.get("content_hash") or "",
        "parent_doc_id": _none(raw.get("parent_doc_id")),
        "series_id": _none(raw.get("series_id")),
        "is_latest_in_series": bool(raw.get("is_latest_in_series", True)),
        "latest_in_series_doc_id": _none(raw.get("latest_in_series_doc_id")),
        "parse_status": _none(raw.get("parse_status")),
        "extra": extra,
        }
    )


def chunk_row(raw: dict) -> dict:
    return _sanitize(
        {
            "chunk_id": raw["chunk_id"],
            "doc_id": raw["doc_id"],
            "chunk_index": int(raw.get("chunk_index") or 0),
            "chunk_total": int(raw.get("chunk_total") or 1),
            "section_heading": raw.get("section_heading") or "",
            "text": raw.get("text") or "",
            "embed_text": raw.get("embed_text") or raw.get("text") or "",
            "char_start": raw.get("char_start"),
            "char_end": raw.get("char_end"),
        }
    )


def attachment_rows(raw: dict) -> list[dict]:
    rows = []
    for item in raw.get("attachments") or []:
        url = item.get("url") or ""
        if not url:
            continue
        rows.append(
            _sanitize(
                {
                    "parent_doc_id": raw["doc_id"],
                    "url": url,
                    "attachment_doc_id": _none(item.get("attachment_doc_id")),
                    "name": item.get("name") or "",
                    "status": item.get("status") or "",
                    "has_text": bool(item.get("has_text")),
                }
            )
        )
    return rows


def upsert_documents(session, rows: list[dict]) -> None:
    stmt = pg_insert(Document).values(rows)
    update = {
        col: stmt.excluded[col]
        for col in (
            "doc_type",
            "doc_type_refined",
            "title_raw",
            "title_normalized",
            "summary",
            "body_clean",
            "url",
            "host",
            "source",
            "org_group",
            "authority_tier",
            "knowledge_pool",
            "visibility",
            "published_date",
            "audience",
            "topic_tags",
            "key_facts",
            "content_hash",
            "parent_doc_id",
            "series_id",
            "is_latest_in_series",
            "latest_in_series_doc_id",
            "parse_status",
            "extra",
        )
    }
    stmt = stmt.on_conflict_do_update(index_elements=[Document.doc_id], set_=update)
    session.execute(stmt)


def upsert_attachments(session, rows: list[dict]) -> None:
    # 同一批内 (parent_doc_id, url) 可能重复，ON CONFLICT 不允许一次影响同一行两次
    deduped = {(row["parent_doc_id"], row["url"]): row for row in rows}
    rows = list(deduped.values())
    stmt = pg_insert(DocAttachment).values(rows)
    update = {
        col: stmt.excluded[col]
        for col in ("attachment_doc_id", "name", "status", "has_text")
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=[DocAttachment.parent_doc_id, DocAttachment.url], set_=update
    )
    session.execute(stmt)


def upsert_chunks(session, rows: list[dict]) -> None:
    stmt = pg_insert(Chunk).values(rows)
    update = {
        col: stmt.excluded[col]
        for col in (
            "doc_id",
            "chunk_index",
            "chunk_total",
            "section_heading",
            "text",
            "embed_text",
            "char_start",
            "char_end",
        )
    }
    stmt = stmt.on_conflict_do_update(index_elements=[Chunk.chunk_id], set_=update)
    session.execute(stmt)


def es_index_name() -> str:
    return f"{get_settings().es_index_prefix}_chunks"


def qdrant_collection() -> str:
    return f"{get_settings().es_index_prefix}_chunks"


def es_mapping() -> dict:
    return {
        "settings": {
            "number_of_shards": 1,
            "number_of_replicas": 0,
        },
        "mappings": {
            "properties": {
                "chunk_id": {"type": "keyword"},
                "doc_id": {"type": "keyword"},
                "chunk_index": {"type": "integer"},
                "chunk_total": {"type": "integer"},
                "text": {
                    "type": "text",
                    "analyzer": "ik_max_word",
                    "search_analyzer": "ik_smart",
                },
                "title_normalized": {
                    "type": "text",
                    "analyzer": "ik_max_word",
                    "search_analyzer": "ik_smart",
                    "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
                },
                "section_heading": {
                    "type": "text",
                    "analyzer": "ik_max_word",
                    "search_analyzer": "ik_smart",
                },
                "topic_tags": {"type": "keyword"},
                "source": {"type": "keyword"},
                "host": {"type": "keyword"},
                "url": {"type": "keyword", "index": False},
                "knowledge_pool": {"type": "keyword"},
                "visibility": {"type": "keyword"},
                "doc_type_refined": {"type": "keyword"},
                "authority_tier": {"type": "integer"},
                "published_date": {"type": "date"},
                "audience": {"type": "keyword"},
                "is_latest_in_series": {"type": "boolean"},
                "series_id": {"type": "keyword"},
                "parent_doc_id": {"type": "keyword"},
            }
        },
    }


def ensure_es_index(es: Elasticsearch) -> None:
    index = es_index_name()
    if es.indices.exists(index=index):
        return
    mapping = es_mapping()
    es.indices.create(
        index=index,
        settings=mapping["settings"],
        mappings=mapping["mappings"],
    )
    log(f"created ES index {index}")


def ensure_qdrant_collection(client: QdrantClient) -> None:
    name = qdrant_collection()
    if client.collection_exists(name):
        return
    client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(
            size=get_settings().embedding_dim, distance=Distance.COSINE
        ),
    )
    log(f"created Qdrant collection {name}")


def es_source(row: dict, raw: dict) -> dict:
    return {
        "chunk_id": row["chunk_id"],
        "doc_id": row["doc_id"],
        "chunk_index": row["chunk_index"],
        "chunk_total": row["chunk_total"],
        "text": row["text"],
        "title_normalized": raw.get("title_normalized") or "",
        "section_heading": row["section_heading"],
        "topic_tags": raw.get("topic_tags") or [],
        "source": raw.get("source") or "",
        "host": raw.get("host") or "",
        "url": raw.get("url") or "",
        "knowledge_pool": raw.get("knowledge_pool") or "",
        "visibility": raw.get("visibility") or "",
        "doc_type_refined": raw.get("doc_type_refined") or "",
        "authority_tier": int(raw.get("authority_tier") or 3),
        "published_date": raw.get("published_date") or None,
        "audience": raw.get("audience") or [],
        "is_latest_in_series": bool(raw.get("is_latest_in_series", True)),
        "series_id": raw.get("series_id") or None,
        "parent_doc_id": raw.get("parent_doc_id") or None,
    }


def qdrant_payload(row: dict, raw: dict) -> dict:
    return {
        "chunk_id": row["chunk_id"],
        "doc_id": row["doc_id"],
        "title": raw.get("title_normalized") or "",
        "url": raw.get("url") or "",
        "knowledge_pool": raw.get("knowledge_pool") or "",
        "visibility": raw.get("visibility") or "",
        "doc_type_refined": raw.get("doc_type_refined") or "",
        "authority_tier": int(raw.get("authority_tier") or 3),
        "published_date": raw.get("published_date") or None,
        "audience": raw.get("audience") or [],
        "is_latest_in_series": bool(raw.get("is_latest_in_series", True)),
        "series_id": raw.get("series_id") or None,
        "parent_doc_id": raw.get("parent_doc_id") or None,
    }


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


def run_import(scope: str, limit: int = 0, skip_vectors: bool = False) -> dict:
    settings = get_settings()
    payload = latest_payload()
    if payload is None:
        raise SystemExit("未找到 LATEST.json")
    release_run = payload.get("run_id", "unknown")
    delivery = resolve_delivery_dir()
    if not delivery.exists():
        raise SystemExit(f"交付目录不存在：{delivery}")

    run_key = f"{release_run}#{scope}"
    started = time.time()
    counts = {"documents": 0, "attachments": 0, "chunks": 0}

    es = Elasticsearch(settings.es_url, request_timeout=60)
    qdrant = QdrantClient(url=settings.qdrant_url, timeout=120)
    embedder = get_embedder()

    ensure_es_index(es)
    ensure_qdrant_collection(qdrant)

    session = SessionLocal()
    run_row = session.get(ImportRun, run_key)
    if run_row is None:
        run_row = ImportRun(
            run_id=run_key,
            generation=release_run,
            source_manifest_sha=None,
            status="running",
            detail={},
        )
        session.add(run_row)
    else:
        run_row.status = "running"
        run_row.finished_at = None
    session.commit()

    try:
        log(f"importing documents from {delivery}")
        doc_batch: list[dict] = []
        attach_batch: list[dict] = []
        with gzip.open(delivery / "documents.jsonl.gz", "rt", encoding="utf-8") as fh:
            for line in fh:
                raw = json.loads(line)
                doc_batch.append(doc_row(raw))
                attach_batch.extend(attachment_rows(raw))
                counts["documents"] += 1

                if len(doc_batch) >= DOC_BATCH:
                    upsert_documents(session, doc_batch)
                    if attach_batch:
                        upsert_attachments(session, attach_batch)
                    session.commit()
                    counts["attachments"] += len(attach_batch)
                    doc_batch, attach_batch = [], []
                    if counts["documents"] % 10000 == 0:
                        log(f"  documents: {counts['documents']}")
                    if limit and counts["documents"] >= limit:
                        break
        if doc_batch:
            upsert_documents(session, doc_batch)
            if attach_batch:
                upsert_attachments(session, attach_batch)
            session.commit()
            counts["attachments"] += len(attach_batch)
        log(f"documents done: {counts['documents']} (attachments {counts['attachments']})")

        log("importing chunks + building indexes")
        chunk_pg: list[dict] = []
        chunk_raw: list[dict] = []
        with gzip.open(delivery / "chunks.jsonl.gz", "rt", encoding="utf-8") as fh:
            for line in fh:
                raw = json.loads(line)
                if scope != "all" and raw.get("knowledge_pool") != scope:
                    continue
                row = chunk_row(raw)
                chunk_pg.append(row)
                chunk_raw.append(raw)

                if len(chunk_pg) >= CHUNK_BATCH:
                    _flush_chunks(
                        session, es, qdrant, embedder, chunk_pg, chunk_raw, skip_vectors
                    )
                    counts["chunks"] += len(chunk_pg)
                    chunk_pg, chunk_raw = [], []
                    if counts["chunks"] % 20000 == 0:
                        log(f"  chunks: {counts['chunks']}")
                    if limit and counts["chunks"] >= limit:
                        break
        if chunk_pg:
            _flush_chunks(
                session, es, qdrant, embedder, chunk_pg, chunk_raw, skip_vectors
            )
            counts["chunks"] += len(chunk_pg)

        es.indices.refresh(index=es_index_name())
        log(f"chunks done: {counts['chunks']}")

        run_row.status = "verified"
        run_row.documents_count = counts["documents"]
        run_row.chunks_count = counts["chunks"]
        run_row.finished_at = datetime.now(timezone.utc)
        run_row.detail = {
            "delivery": str(delivery),
            "scope": scope,
            "attachments": counts["attachments"],
            "embedding_provider": settings.embedding_provider,
            "elapsed_s": round(time.time() - started, 1),
        }
        session.commit()
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        run_row = session.get(ImportRun, run_key)
        if run_row is not None:
            run_row.status = "failed"
            run_row.detail = {"error": str(exc)[:1000]}
            session.commit()
        raise
    finally:
        session.close()

    result = {
        "run_id": run_key,
        "documents": counts["documents"],
        "chunks": counts["chunks"],
        "attachments": counts["attachments"],
        "elapsed_s": round(time.time() - started, 1),
    }
    log(f"done: {result}")
    return result


def _flush_chunks(
    session,
    es: Elasticsearch,
    qdrant: QdrantClient,
    embedder,
    rows: list[dict],
    raws: list[dict],
    skip_vectors: bool,
) -> None:
    upsert_chunks(session, rows)
    session.commit()

    actions = [
        {
            "_index": es_index_name(),
            "_id": row["chunk_id"],
            "_source": es_source(row, raw),
        }
        for row, raw in zip(rows, raws)
    ]
    bulk(es.options(request_timeout=120), actions, refresh=False)

    if not skip_vectors:
        vectors = embedder.embed_many([row["embed_text"] for row in rows])
        points = [
            PointStruct(
                id=point_id(row["chunk_id"]),
                vector=vec,
                payload=qdrant_payload(row, raw),
            )
            for row, raw, vec in zip(rows, raws, vectors)
        ]
        qdrant.upsert(collection_name=qdrant_collection(), points=points)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导入交付包")
    parser.add_argument("--scope", default="core", choices=["core", "academic", "news_archive", "publicity", "all"])
    parser.add_argument("--limit", type=int, default=0, help="仅导入前 N 篇文档（冒烟用）")
    parser.add_argument("--skip-vectors", action="store_true", help="不写 Qdrant")
    args = parser.parse_args(argv)

    run_import(scope=args.scope, limit=args.limit, skip_vectors=args.skip_vectors)
    return 0


if __name__ == "__main__":
    sys.exit(main())
