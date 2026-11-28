from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.records import router as records_router
from app.api.search import router as search_router
from app.settings import get_settings

settings = get_settings()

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

**当前阶段**：阶段 A（底座与健康检查）。检索、记录读取、评测接口将按阶段补充。
"""

app = FastAPI(
    title="CCNU KB Service",
    version="0.1.0",
    description=DESCRIPTION,
    openapi_tags=TAGS_METADATA,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact={"name": "知识整理组"},
    license_info={"name": "Internal Use Only"},
)

app.include_router(health_router)
app.include_router(search_router)
app.include_router(records_router)


@app.get("/", summary="服务信息", tags=["health"])
def root() -> dict:
    return {
        "service": settings.app_name,
        "version": "0.1.0",
        "app_mode": settings.app_mode,
        "docs": "/docs",
        "openapi": "/openapi.json",
    }
