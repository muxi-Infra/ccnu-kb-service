from fastapi import APIRouter

from app.api.v1 import health, records, search

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(search.router)
api_router.include_router(records.router)

__all__ = ["api_router"]
