from functools import lru_cache

from elasticsearch import Elasticsearch

from app.core.config import get_settings


@lru_cache
def get_es() -> Elasticsearch:
    settings = get_settings()
    return Elasticsearch(settings.es_url, request_timeout=10, max_retries=1)


def close_es() -> None:
    if get_es.cache_info().currsize:
        get_es().close()
        get_es.cache_clear()
