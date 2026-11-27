from fastapi import FastAPI

from app.api.health import router as health_router
from app.settings import get_settings

settings = get_settings()

app = FastAPI(
    title="CCNU KB Service",
    version="0.1.0",
    description="华师 Agentic 知识库 · 检索与知识整理服务",
)

app.include_router(health_router)


@app.get("/")
def root() -> dict:
    return {
        "service": settings.app_name,
        "version": "0.1.0",
        "app_mode": settings.app_mode,
        "docs": "/docs",
    }
