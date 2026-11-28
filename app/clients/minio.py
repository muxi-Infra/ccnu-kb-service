from functools import lru_cache

from minio import Minio

from app.core.config import get_settings


@lru_cache
def get_minio() -> Minio:
    settings = get_settings()
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


def close_minio() -> None:
    # MinIO 客户端基于 urllib3，无显式 close，清缓存即可
    if get_minio.cache_info().currsize:
        get_minio.cache_clear()
