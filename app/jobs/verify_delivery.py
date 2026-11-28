"""交付包校验：SHA-256、文档/切块计数、切块长度上限。

用法（容器内）：
    python -m app.jobs.verify_delivery \
        --latest /data/ccnu_kb/LATEST.json --report /reports/verify.json
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path


def sha256_file(path: Path, block: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(block), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_latest(latest_path: Path) -> dict:
    payload = json.loads(latest_path.read_text(encoding="utf-8"))
    return payload


def resolve_delivery(latest_path: Path, payload: dict) -> Path:
    candidate = Path(payload.get("delivery_dir") or "")
    if candidate.is_absolute() and candidate.exists():
        return candidate
    return latest_path.parent / "releases" / payload["run_id"] / "05_delivery"


def verify_checksums(delivery: Path) -> list[dict]:
    checksum_file = delivery / "checksums.sha256"
    results = []
    for line in checksum_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected, rel = line.split(maxsplit=1)
        path = delivery / rel.strip()
        if not path.exists():
            results.append({"file": rel, "ok": False, "error": "missing"})
            continue
        actual = sha256_file(path)
        results.append({"file": rel, "ok": actual == expected, "sha256": actual})
    return results


def count_lines(path: Path) -> int:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return sum(1 for _ in fh)


def max_chunk_chars(path: Path) -> int:
    longest = 0
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            chunk = json.loads(line)
            longest = max(longest, len(chunk.get("text", "")))
    return longest


def verify(latest_path: Path) -> dict:
    payload = load_latest(latest_path)
    delivery = resolve_delivery(latest_path, payload)

    checksums = verify_checksums(delivery)
    documents_count = count_lines(delivery / "documents.jsonl.gz")
    chunks_count = count_lines(delivery / "chunks.jsonl.gz")
    max_chunk = max_chunk_chars(delivery / "chunks.jsonl.gz")

    checks = {
        "checksums_ok": all(item["ok"] for item in checksums),
        "documents_count_ok": documents_count == payload.get("documents_count"),
        "chunks_count_ok": chunks_count == payload.get("chunks_count"),
        "chunk_length_ok": max_chunk <= 875,
    }

    return {
        "run_id": payload.get("run_id"),
        "as_of": payload.get("as_of"),
        "delivery_dir": str(delivery),
        "documents_count": documents_count,
        "chunks_count": chunks_count,
        "max_chunk_chars": max_chunk,
        "checks": checks,
        "checksums": checksums,
        "ok": all(checks.values()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验交付包完整性")
    parser.add_argument("--latest", default="/data/ccnu_kb/LATEST.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    report = verify(Path(args.latest))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)

    if args.report:
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n", encoding="utf-8")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
