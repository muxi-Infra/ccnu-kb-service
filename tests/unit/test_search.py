import pytest
from pydantic import ValidationError

from app.core.errors import InvalidCursorError
from app.schemas.search import KeywordSpec, SearchRequest
from app.services.search import (
    build_es_query,
    decode_cursor,
    encode_cursor,
    query_fingerprint,
)


def test_request_requires_positive_condition() -> None:
    with pytest.raises(ValidationError):
        SearchRequest(q=None, keywords=None)


def test_request_accepts_keyword_only() -> None:
    req = SearchRequest(keywords=KeywordSpec(all=["转专业"]))
    assert req.pools == ["core"]


def test_es_query_applies_visibility_and_pool_filters() -> None:
    req = SearchRequest(q="转专业怎么申请", page_size=10)
    query = build_es_query(req, ("public", "project"))
    filters = query["bool"]["filter"]

    assert {"terms": {"knowledge_pool": ["core"]}} in filters
    assert {"terms": {"visibility": ["public", "project"]}} in filters
    assert query["bool"]["must"], "q 应进入 must"


def test_es_query_keywords_semantics() -> None:
    req = SearchRequest(
        keywords=KeywordSpec(
            all=["转专业"], any=["报名", "申请"], exclude=["博士"], phrases=["提前两天"]
        )
    )
    query = build_es_query(req, ("public",))
    bool_query = query["bool"]

    assert bool_query["minimum_should_match"] == 1
    assert len(bool_query["should"]) == 2
    assert any("match_phrase" in clause for clause in bool_query["must"])
    assert len(bool_query["must_not"]) == 1


def test_authority_filter() -> None:
    req = SearchRequest(q="转专业", authority_min=1)
    query = build_es_query(req, ("public",))
    assert {"range": {"authority_tier": {"lte": 1}}} in query["bool"]["filter"]


def test_cursor_roundtrip_and_mismatch() -> None:
    req = SearchRequest(q="转专业")
    fingerprint = query_fingerprint(req)
    cursor = encode_cursor(20, fingerprint)

    assert decode_cursor(cursor, fingerprint) == 20

    other = query_fingerprint(SearchRequest(q="奖学金"))
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, other)

    with pytest.raises(InvalidCursorError):
        decode_cursor("not-base64", fingerprint)


def test_keyword_filter_is_hard_constraint() -> None:
    from types import SimpleNamespace

    from app.services.search import _keyword_ok

    doc = SimpleNamespace(
        title_normalized="2026年跨学院转专业通知", body_clean="报名截止 9 月 5 日"
    )
    assert _keyword_ok(doc, KeywordSpec(all=["转专业"], any=["报名", "面试"]))
    assert not _keyword_ok(doc, KeywordSpec(all=["转专业", "笔试"]))
    assert not _keyword_ok(doc, KeywordSpec(exclude=["报名"]))
    assert _keyword_ok(doc, None)
