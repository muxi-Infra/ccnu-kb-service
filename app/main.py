"""应用入口：工厂 + 生命周期 + 请求中间件 + 全局错误处理。"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.v1.router import api_router
from app.clients import close_clients
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import (
    configure_logging,
    new_request_id,
    reset_request_id,
    set_request_id,
)

logger = logging.getLogger("app.http")

TAGS_METADATA = [
    {
        "name": "health",
        "description": "存活与就绪探针。编排系统用它判断容器是否可接流量。",
    },
    {
        "name": "search",
        "description": "混合检索：BM25（ES + IK）与稠密向量（Qdrant）双路召回后融合。",
    },
    {
        "name": "records",
        "description": "按 ID 读取完整记录：正文、附件、父通知、版本链。",
    },
]

DESCRIPTION = """
华师 Agentic 知识库的检索与知识整理服务。

**数据来源**：数据组交付包（`documents.jsonl.gz` / `chunks.jsonl.gz` / `kb_catalog/`），
通过 `LATEST.json` 指向当前验收通过版本。

**两条硬规则**：

1. **可见性由服务端解析**：客户端不能传 `visibility`。
   `campus` 模式返回 `public + project`，`public` 模式只返回 `public`；
   个人名单类隔离内容永不进入默认结果。
2. **默认只查 `core` 池**：`academic` / `news_archive` / `publicity` 需显式指定。

**错误体**：统一为 `{code, message, request_id}`，便于日志排查。
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("service starting: %s %s", settings.app_name, settings.app_version)
    yield
    close_clients()
    logger.info("service stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="CCNU KB Service",
        version=settings.app_version,
        description=DESCRIPTION,
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        contact={"name": "知识整理组"},
        license_info={"name": "Internal Use Only"},
        lifespan=lifespan,
    )

    install_error_handlers(app)
    app.include_router(api_router)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or new_request_id()
        token = set_request_id(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            duration_ms = (time.perf_counter() - started) * 1000
            logger.info(
                "%s %s -> %s (%.1fms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
            return response
        finally:
            reset_request_id(token)

    @app.get("/", summary="服务信息", tags=["health"])
    def root() -> dict:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "app_mode": settings.app_mode,
            "docs": "/docs",
            "openapi": "/openapi.json",
        }

    return app


app = create_app()
