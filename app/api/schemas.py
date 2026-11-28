from typing import Literal

from pydantic import BaseModel, Field, model_validator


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


# --------------------------------------------------------------------- search
class KeywordSpec(BaseModel):
    all: list[str] = Field(default_factory=list, description="要求全部命中")
    any: list[str] = Field(default_factory=list, description="至少命中一项")
    exclude: list[str] = Field(default_factory=list, description="命中任一项即排除")
    phrases: list[str] = Field(default_factory=list, description="要求短语连续出现")


class SearchRequest(BaseModel):
    q: str | None = Field(None, description="自然语言问题，用于排序；也可只用关键词")
    keywords: KeywordSpec | None = Field(None, description="显式筛选条件")
    pools: list[str] = Field(
        default_factory=lambda: ["core"],
        description="知识池，默认 core；可多选 core/academic/news_archive/publicity",
    )
    doc_types: list[str] = Field(default_factory=list, description="精细文档类型过滤")
    audiences: list[str] = Field(default_factory=list, description="受众过滤")
    authority_min: int | None = Field(
        None, ge=1, le=3, description="权威级别下限：1 最高，传 1 表示只要校级"
    )
    page_size: int = Field(10, ge=1, le=50)
    cursor: str | None = Field(None, description="上一页返回的 next_cursor")

    @model_validator(mode="after")
    def _check_query(self) -> "SearchRequest":
        spec = self.keywords
        has_positive = bool(
            (spec and (spec.all or spec.any or spec.phrases)) if spec else False
        )
        if not self.q and not has_positive:
            raise ValueError("至少提供 q 或一个正向匹配条件（keywords.all/any/phrases）")
        return self


class SearchItem(BaseModel):
    id: str = Field(..., description="记录 ID（doc_id）")
    title: str
    summary: str
    url: str
    snippet: str | None = Field(None, description="命中片段，便于判断相关性")
    published_date: str | None = None
    knowledge_pool: str
    doc_type_refined: str
    authority_tier: int
    visibility: str
    score: float


class SearchResponse(BaseModel):
    items: list[SearchItem]
    next_cursor: str | None = Field(None, description="传回 cursor 取下一页；null 表示已读完")
    truncated: bool = Field(False, description="候选被上限截断，建议缩小范围")
    vector_used: bool = Field(True, description="向量路是否参与本次召回")
    took_ms: int
