"""混合检索：Elasticsearch BM25 + Qdrant 向量 → RRF 融合 → PostgreSQL 组装。"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from functools import lru_cache

from elasticsearch import Elasticsearch
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny, Range
from sqlalchemy import select

from app.api.schemas import SearchItem, SearchRequest, SearchResponse
from app.db.engine import SessionLocal
from app.db.models import Document
from app.services.embedding import get_embedder
from app.settings import get_settings

RRF_K = 60
ES_CANDIDATES = 100
VECTOR_CANDIDATES = 100
MAX_CANDIDATES = 200
TEXT_FIELDS = ["title_normalized^3", "topic_tags^2.5", "section_heading^1.5", "text"]


class InvalidCursor(Exception):
    """游标过期或查询条件已变化。"""


@lru_cache
def _es() -> Elasticsearch:
    return Elasticsearch(get_settings().es_url, request_timeout=10, max_retries=1)


@lru_cache
def _qdrant() -> QdrantClient:
    return QdrantClient(url=get_settings().qdrant_url, timeout=10)


def _index() -> str:
    return f"{get_settings().es_index_prefix}_chunks"


def _collection() -> str:
    return f"{get_settings().es_index_prefix}_chunks"


# --------------------------------------------------------------------- 查询构建
def build_es_query(req: SearchRequest, allowed_visibility: tuple[str, ...]) -> dict:
    must: list[dict] = []
    should: list[dict] = []
    must_not: list[dict] = []
    filters: list[dict] = []

    if req.q:
        must.append({"multi_match": {"query": req.q, "fields": TEXT_FIELDS}})

    spec = req.keywords
    if spec:
        for term in spec.all:
            must.append({"multi_match": {"query": term, "fields": TEXT_FIELDS}})
        for phrase in spec.phrases:
            must.append({"match_phrase": {"text": phrase}})
        should.extend(
            {"multi_match": {"query": term, "fields": TEXT_FIELDS}} for term in spec.any
        )
        for term in spec.exclude:
            must_not.append({"multi_match": {"query": term, "fields": TEXT_FIELDS}})

    filters.append({"terms": {"knowledge_pool": req.pools}})
    filters.append({"terms": {"visibility": list(allowed_visibility)}})
    if req.doc_types:
        filters.append({"terms": {"doc_type_refined": req.doc_types}})
    if req.audiences:
        filters.append({"terms": {"audience": req.audiences}})
    if req.authority_min:
        filters.append({"range": {"authority_tier": {"lte": req.authority_min}}})

    bool_query: dict = {"must": must, "filter": filters, "must_not": must_not}
    if should:
        bool_query["should"] = should
        bool_query["minimum_should_match"] = 1
    return {"bool": bool_query}


def _vector_filter(req: SearchRequest, allowed_visibility: tuple[str, ...]) -> Filter:
    must = [
        FieldCondition(key="knowledge_pool", match=MatchAny(any=req.pools)),
        FieldCondition(key="visibility", match=MatchAny(any=list(allowed_visibility))),
    ]
    if req.doc_types:
        must.append(
            FieldCondition(key="doc_type_refined", match=MatchAny(any=req.doc_types))
        )
    if req.audiences:
        must.append(FieldCondition(key="audience", match=MatchAny(any=req.audiences)))
    if req.authority_min:
        must.append(
            FieldCondition(key="authority_tier", range=Range(lte=req.authority_min))
        )
    return Filter(must=must)


def _query_text(req: SearchRequest) -> str:
    parts: list[str] = []
    if req.q:
        parts.append(req.q)
    if req.keywords:
        parts.extend(req.keywords.all)
        parts.extend(req.keywords.any)
        parts.extend(req.keywords.phrases)
    return " ".join(parts) or "华中师范大学"


# --------------------------------------------------------------------- 检索
def _es_search(query: dict) -> list[dict]:
    response = _es().search(
        index=_index(),
        query=query,
        size=ES_CANDIDATES,
        _source=["chunk_id", "doc_id", "text"],
    )
    return list(response["hits"]["hits"])


def _vector_search(req: SearchRequest, allowed_visibility: tuple[str, ...]) -> list:
    embedder = get_embedder()
    try:
        vector = embedder.embed_many([_query_text(req)])[0]
    finally:
        embedder.close()
    return _qdrant().search(
        collection_name=_collection(),
        query_vector=vector,
        limit=VECTOR_CANDIDATES,
        query_filter=_vector_filter(req, allowed_visibility),
        with_payload=True,
    )


def _fuse(es_hits: list[dict], vector_hits: list) -> tuple[list[tuple[str, float]], dict]:
    scores: dict[str, float] = {}
    chunks: dict[str, str] = {}

    for rank, hit in enumerate(es_hits):
        source = hit["_source"]
        doc_id = source["doc_id"]
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (RRF_K + rank + 1)
        chunks.setdefault(doc_id, source.get("text") or "")

    for rank, hit in enumerate(vector_hits):
        payload = hit.payload or {}
        doc_id = payload.get("doc_id")
        if not doc_id:
            continue
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (RRF_K + rank + 1)

    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return ordered, chunks


def _load_docs(doc_ids: list[str]) -> dict[str, Document]:
    if not doc_ids:
        return {}
    session = SessionLocal()
    try:
        rows = session.scalars(select(Document).where(Document.doc_id.in_(doc_ids))).all()
        return {row.doc_id: row for row in rows}
    finally:
        session.close()


def _snippet(text: str, terms: list[str], width: int = 120) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    for term in terms:
        if not term:
            continue
        position = cleaned.find(term)
        if position >= 0:
            start = max(0, position - 30)
            piece = cleaned[start : start + width]
            return ("…" if start else "") + piece + ("…" if start + width < len(cleaned) else "")
    return cleaned[:width] + ("…" if len(cleaned) > width else "")


# --------------------------------------------------------------------- 游标
def query_fingerprint(req: SearchRequest) -> str:
    payload = req.model_dump(exclude={"cursor", "page_size"})
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def encode_cursor(offset: int, fingerprint: str) -> str:
    raw = f"{offset}:{fingerprint}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str, fingerprint: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        offset_text, stored = raw.split(":", 1)
        offset = int(offset_text)
    except Exception as exc:  # noqa: BLE001
        raise InvalidCursor("cursor is not decodable") from exc
    if stored != fingerprint:
        raise InvalidCursor("query changed")
    return offset


def _keyword_ok(document: Document, spec) -> bool:
    """显式关键词是硬约束：向量路召回的文档也必须满足。"""
    if spec is None:
        return True
    haystack = f"{document.title_normalized}\n{document.body_clean}".lower()
    for term in spec.all:
        if term.lower() not in haystack:
            return False
    for phrase in spec.phrases:
        if phrase.lower() not in haystack:
            return False
    if spec.any and not any(term.lower() in haystack for term in spec.any):
        return False
    for term in spec.exclude:
        if term.lower() in haystack:
            return False
    return True


# --------------------------------------------------------------------- 入口
def search(req: SearchRequest) -> SearchResponse:
    started = time.time()
    settings = get_settings()
    allowed = settings.allowed_visibility
    fingerprint = query_fingerprint(req)
    offset = decode_cursor(req.cursor, fingerprint) if req.cursor else 0

    es_hits = _es_search(build_es_query(req, allowed))

    vector_used = True
    try:
        vector_hits = _vector_search(req, allowed)
    except Exception:  # noqa: BLE001 - 向量路失败时降级为纯 BM25
        vector_hits = []
        vector_used = False

    fused, chunks = _fuse(es_hits, vector_hits)
    truncated = len(es_hits) >= ES_CANDIDATES or len(vector_hits) >= VECTOR_CANDIDATES

    candidates = fused[:MAX_CANDIDATES]
    docs = _load_docs([doc_id for doc_id, _ in candidates])
    filtered = [
        (doc_id, score)
        for doc_id, score in candidates
        if doc_id in docs and _keyword_ok(docs[doc_id], req.keywords)
    ]

    page = filtered[offset : offset + req.page_size]

    terms = [req.q] if req.q else []
    if req.keywords:
        terms.extend(req.keywords.all)
        terms.extend(req.keywords.any)
        terms.extend(req.keywords.phrases)
    terms = [term for term in terms if term]

    items: list[SearchItem] = []
    for doc_id, score in page:
        document = docs.get(doc_id)
        if document is None:
            continue
        text = chunks.get(doc_id) or document.body_clean
        items.append(
            SearchItem(
                id=document.doc_id,
                title=document.title_normalized or document.title_raw,
                summary=document.summary,
                url=document.url,
                snippet=_snippet(text, terms),
                published_date=(
                    document.published_date.isoformat()
                    if document.published_date
                    else None
                ),
                knowledge_pool=document.knowledge_pool,
                doc_type_refined=document.doc_type_refined,
                authority_tier=document.authority_tier,
                visibility=document.visibility,
                score=round(score, 6),
            )
        )

    next_offset = offset + req.page_size
    next_cursor = (
        encode_cursor(next_offset, fingerprint) if next_offset < len(filtered) else None
    )

    return SearchResponse(
        items=items,
        next_cursor=next_cursor,
        truncated=truncated,
        vector_used=vector_used,
        took_ms=int((time.time() - started) * 1000),
    )
