from app.clients.es import close_es, get_es
from app.clients.minio import close_minio, get_minio
from app.clients.qdrant import close_qdrant, get_qdrant


def close_clients() -> None:
    """应用关闭时释放连接（在 lifespan 中调用）。"""
    close_es()
    close_qdrant()
    close_minio()


__all__ = ["close_clients", "get_es", "get_minio", "get_qdrant"]
