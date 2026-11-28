"""依赖健康检查。"""

from __future__ import annotations

from sqlalchemy import text

from app.clients import get_es, get_minio, get_qdrant
from app.core.config import get_settings
from app.db.base import engine
from app.services.delivery import resolve_delivery_dir


def check_postgres() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001 - 健康检查需要吞掉所有异常
        return {"ok": False, "error": str(exc)[:300]}


def check_elasticsearch() -> dict:
    try:
        info = get_es().info()
        return {"ok": True, "version": info["version"]["number"]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_qdrant() -> dict:
    try:
        collections = get_qdrant().get_collections()
        return {"ok": True, "collections": len(collections.collections)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_minio() -> dict:
    try:
        buckets = get_minio().list_buckets()
        return {"ok": True, "buckets": [bucket.name for bucket in buckets]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def check_delivery() -> dict:
    try:
        delivery = resolve_delivery_dir()
        return {"ok": delivery.exists(), "delivery_dir": str(delivery)}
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
