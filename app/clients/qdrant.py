from functools import lru_cache

from qdrant_client import QdrantClient

from app.core.config import get_settings


@lru_cache
def get_qdrant() -> QdrantClient:
    return QdrantClient(url=get_settings().qdrant_url, timeout=60)


def close_qdrant() -> None:
    if get_qdrant.cache_info().currsize:
        get_qdrant().close()
        get_qdrant.cache_clear()
