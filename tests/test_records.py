from datetime import date
from types import SimpleNamespace

from app.services.records import _ref, is_orphan


def test_ref_serializes_date() -> None:
    ref = _ref(
        SimpleNamespace(
            doc_id="DOC-1",
            title_normalized="标题",
            title_raw="raw",
            url="https://example.com/a",
            published_date=date(2026, 1, 2),
        )
    )
    assert ref.id == "DOC-1"
    assert ref.title == "标题"
    assert ref.published_date == "2026-01-02"


def test_ref_falls_back_to_raw_title() -> None:
    ref = _ref(
        SimpleNamespace(
            doc_id="ATT-1",
            title_normalized="",
            title_raw="附件原名.docx",
            url="https://example.com/f.docx",
            published_date=None,
        )
    )
    assert ref.title == "附件原名.docx"
    assert ref.published_date is None


def test_orphan_rule() -> None:
    assert is_orphan("attachment", "") is True
    assert is_orphan("attachment", None) is True
    assert is_orphan("attachment", "DOC-1") is False
    assert is_orphan("notice", "") is False
