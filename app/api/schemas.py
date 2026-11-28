from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ErrorDetail(BaseModel):
    code: str = Field(..., examples=["invalid_cursor"], description="机器可读的错误码")
    message: str = Field(..., examples=["游标失效或查询条件已变化"], description="人类可读说明")


class ErrorResponse(BaseModel):
    detail: ErrorDetail


class HealthResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"status": "ok"}]}
    )

    status: str = Field(..., examples=["ok"], description="进程存活状态，正常时恒为 ok")


class ComponentCheck(BaseModel):
    ok: bool = Field(..., description="该依赖当前是否可用")
    error: str | None = Field(None, description="失败摘要，仅在 ok=false 时出现")
    version: str | None = Field(None, description="Elasticsearch 版本号")
    collections: int | None = Field(None, description="Qdrant collection 数量")
    buckets: list[str] | None = Field(None, description="MinIO 桶列表")
    delivery_dir: str | None = Field(None, description="解析到的交付包目录")


class ReadyzResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "ok": True,
                    "app_mode": "campus",
                    "checks": {
                        "postgres": {"ok": True},
                        "elasticsearch": {"ok": True, "version": "8.15.3"},
                        "qdrant": {"ok": True, "collections": 1},
                        "minio": {"ok": True, "buckets": []},
                        "delivery": {
                            "ok": True,
                            "delivery_dir": "/data/ccnu_kb/releases/kb-20261126-v2-ocr/05_delivery",
                        },
                    },
                }
            ]
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "all": ["转专业"],
                    "any": ["报名", "申请"],
                    "exclude": ["博士"],
                    "phrases": ["提前两天"],
                }
            ]
        }
    )

    all: list[str] = Field(default_factory=list, description="要求全部命中")
    any: list[str] = Field(default_factory=list, description="至少命中一项")
    exclude: list[str] = Field(default_factory=list, description="命中任一项即排除")
    phrases: list[str] = Field(default_factory=list, description="要求短语连续出现")


class SearchRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "q": "跨学院转专业怎么申请",
                    "keywords": {"all": ["转专业"], "any": ["报名", "申请"]},
                    "pools": ["core"],
                    "page_size": 10,
                },
                {
                    "q": "2025年硕士研究生拟录取名单公示",
                    "pools": ["publicity"],
                    "page_size": 5,
                },
            ]
        }
    )

    q: str | None = Field(
        None,
        examples=["跨学院转专业怎么申请"],
        description="自然语言问题，用于排序；也可只用关键词",
    )
    keywords: KeywordSpec | None = Field(None, description="显式筛选条件")
    pools: list[str] = Field(
        default_factory=lambda: ["core"],
        examples=[["core"]],
        description="知识池，默认 core；可多选 core/academic/news_archive/publicity",
    )
    doc_types: list[str] = Field(
        default_factory=list,
        examples=[["notice", "guide"]],
        description="精细文档类型过滤",
    )
    audiences: list[str] = Field(
        default_factory=list, examples=[["本科生"]], description="受众过滤"
    )
    authority_min: int | None = Field(
        None,
        ge=1,
        le=3,
        examples=[1],
        description="权威级别下限：1 最高，传 1 表示只要校级",
    )
    page_size: int = Field(10, ge=1, le=50, examples=[10])
    cursor: str | None = Field(
        None,
        examples=["MTA6YzRmMWQ0ZTk3YTFjZjg2ZQ=="],
        description="上一页返回的 next_cursor",
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "DOC-c30ff5a15fc66f8c",
                    "title": "马克思主义学院2023年本科生跨学院转专业报名通知",
                    "summary": "马克思主义学院面向2022级、2023级全日制本科生开展转专业工作，符合条件者可申请转入思想政治教育或马克思主义理论专业。",
                    "url": "https://marx.ccnu.edu.cn/info/1025/15915.htm",
                    "snippet": "…跨学院转专业需网上报名并提交《马克思主义理论类报名意见表》…",
                    "published_date": "2023-11-23",
                    "knowledge_pool": "core",
                    "doc_type_refined": "notice",
                    "authority_tier": 2,
                    "visibility": "public",
                    "score": 0.0877,
                }
            ]
        }
    )

    id: str = Field(..., examples=["DOC-c30ff5a15fc66f8c"], description="记录 ID（doc_id）")
    title: str = Field(..., examples=["马克思主义学院2023年本科生跨学院转专业报名通知"])
    summary: str
    url: str = Field(..., examples=["https://marx.ccnu.edu.cn/info/1025/15915.htm"])
    snippet: str | None = Field(None, description="命中片段，便于判断相关性")
    published_date: str | None = Field(None, examples=["2023-11-23"])
    knowledge_pool: str = Field(..., examples=["core"])
    doc_type_refined: str = Field(..., examples=["notice"])
    authority_tier: int = Field(..., examples=[2])
    visibility: str = Field(..., examples=["public"])
    score: float = Field(..., examples=[0.0877], description="RRF 融合分（非概率）")


class SearchResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [
                        {
                            "id": "DOC-c30ff5a15fc66f8c",
                            "title": "马克思主义学院2023年本科生跨学院转专业报名通知",
                            "summary": "马克思主义学院面向2022级、2023级全日制本科生开展转专业工作……",
                            "url": "https://marx.ccnu.edu.cn/info/1025/15915.htm",
                            "snippet": "…跨学院转专业需网上报名并提交《马克思主义理论类报名意见表》…",
                            "published_date": "2023-11-23",
                            "knowledge_pool": "core",
                            "doc_type_refined": "notice",
                            "authority_tier": 2,
                            "visibility": "public",
                            "score": 0.0877,
                        }
                    ],
                    "next_cursor": "MTA6YzRmMWQ0ZTk3YTFjZjg2ZQ==",
                    "truncated": True,
                    "vector_used": True,
                    "took_ms": 227,
                }
            ]
        }
    )

    items: list[SearchItem]
    next_cursor: str | None = Field(
        None, description="传回 cursor 取下一页；null 表示已读完"
    )
    truncated: bool = Field(False, description="候选被上限截断，建议缩小范围")
    vector_used: bool = Field(True, description="向量路是否参与本次召回")
    took_ms: int = Field(..., examples=[227])
