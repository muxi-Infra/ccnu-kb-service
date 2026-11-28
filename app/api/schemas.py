from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"], description="进程存活状态，正常时恒为 ok")


class ComponentCheck(BaseModel):
    ok: bool = Field(..., description="该依赖当前是否可用")
    error: str | None = Field(None, description="失败摘要，仅在 ok=false 时出现")
    version: str | None = Field(None, description="Elasticsearch 版本号")
    collections: int | None = Field(None, description="Qdrant collection 数量")
    buckets: list[str] | None = Field(None, description="MinIO 桶列表")
    delivery_dir: str | None = Field(None, description="解析到的交付包目录")


class ReadyzResponse(BaseModel):
    ok: bool = Field(..., description="全部依赖可用时为 true；任一失败返回 503")
    app_mode: Literal["campus", "public"] = Field(
        ..., description="campus：校内环境，可检索 project；public：仅公开内容"
    )
    checks: dict[str, ComponentCheck] = Field(
        ...,
        description="逐依赖检查结果，键为 postgres / elasticsearch / qdrant / minio / delivery",
    )
