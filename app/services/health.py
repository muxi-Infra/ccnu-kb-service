import json
from functools import lru_cache
from pathlib import Path

from elasticsearch import Elasticsearch
from minio import Minio
from qdrant_client import QdrantClient
from sqlalchemy import text

from app.db.engine import engine
from app.settings import get_settings


@lru_cache
def es_client() -> Elasticsearch:
    return Elasticsearch(
        get_settings().es_url, request_timeout=3, max_retries=1, retry_on_timeout=False
    )


@lru_cache
def qdrant_client() -> QdrantClient:
    return QdrantClient(url=get_settings().qdrant_url, timeout=3)


@lru_cache
def minio_client() -> Minio:
    s = get_settings()
    return Minio(
        s.minio_endpoint,
        access_key=s.minio_access_key,
        secret_key=s.minio_secret_key,
        secure=s.minio_secure,
    )


def check_postgres() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001 - 健康检查需要吞掉所有异常
        return {"ok": False, "error": str(exc)[:300]}


def check_elasticsearch() -> dict:
    try:
        info = es_client().info()
        return {"ok": True, "version": info["version"]["number"]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_qdrant() -> dict:
    try:
        collections = qdrant_client().get_collections()
        return {"ok": True, "collections": len(collections.collections)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_minio() -> dict:
    try:
        buckets = minio_client().list_buckets()
        return {"ok": True, "buckets": [b.name for b in buckets]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def resolve_delivery_dir() -> Path:
    """LATEST.json 里的 delivery_dir 可能是别的机器上的绝对路径，这里做兜底。"""
    s = get_settings()
    kb_root = Path(s.data_root) / "ccnu_kb"
    latest = kb_root / "LATEST.json"
    if not latest.exists():
        return kb_root
    payload = json.loads(latest.read_text(encoding="utf-8"))
    run_id = payload.get("run_id", "")
    candidate = Path(payload.get("delivery_dir") or "")
    if candidate.is_absolute() and candidate.exists():
        return candidate
    return kb_root / "releases" / run_id / "05_delivery"


def check_delivery() -> dict:
    try:
        delivery = resolve_delivery_dir()
        exists = delivery.exists()
        return {"ok": exists, "delivery_dir": str(delivery)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_all() -> dict:
    checks = {
        "postgres": check_postgres(),
        "elasticsearch": check_elasticsearch(),
        "qdrant": check_qdrant(),
        "minio": check_minio(),
        "delivery": check_delivery(),
    }
    return {
        "ok": all(item["ok"] for item in checks.values()),
        "app_mode": get_settings().app_mode,
        "checks": checks,
    }
