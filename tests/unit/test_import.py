import json
import math
from pathlib import Path

from app.jobs.import_delivery import _sanitize, doc_row
from app.services.delivery import latest_payload, resolve_delivery_dir
from app.services.embedding import Embedder


def test_stub_embedding_is_deterministic_and_normalized() -> None:
    embedder = Embedder(provider="stub", model="stub", dim=64)
    first = embedder.embed_many(["华中师范大学转专业通知"])
    second = embedder.embed_many(["华中师范大学转专业通知"])
    other = embedder.embed_many(["完全不同的一段文本"])

    assert first == second
    assert first != other
    assert len(first[0]) == 64
    assert math.isclose(math.sqrt(sum(v * v for v in first[0])), 1.0, rel_tol=1e-6)


def test_resolve_delivery_falls_back_when_path_is_foreign(tmp_path: Path) -> None:
    kb_root = tmp_path / "ccnu_kb"
    run_dir = kb_root / "releases" / "kb-test" / "05_delivery"
    run_dir.mkdir(parents=True)
    (kb_root / "LATEST.json").write_text(
        json.dumps(
            {
                "run_id": "kb-test",
                "delivery_dir": r"C:\Users\someone\Desktop\kb\05_delivery",
            }
        ),
        encoding="utf-8",
    )

    payload = latest_payload(tmp_path)
    assert payload["run_id"] == "kb-test"
    assert resolve_delivery_dir(tmp_path) == run_dir


def test_resolve_delivery_without_latest(tmp_path: Path) -> None:
    assert latest_payload(tmp_path) is None
    assert resolve_delivery_dir(tmp_path) == tmp_path / "ccnu_kb"


def test_sanitize_strips_nul_bytes() -> None:
    assert _sanitize("a\x00b") == "ab"
    assert _sanitize(["a\x00", {"k": "x\x00"}]) == ["a", {"k": "x"}]


def test_doc_row_strips_nul_from_text_fields() -> None:
    row = doc_row(
        {
            "doc_id": "DOC-test",
            "doc_type": "notice",
            "title_normalized": "标题\x00",
            "body_clean": "正文\x00内容",
            "key_facts": ["事实\x00"],
        }
    )
    assert "\x00" not in row["body_clean"]
    assert "\x00" not in row["title_normalized"]
    assert "\x00" not in row["key_facts"][0]
