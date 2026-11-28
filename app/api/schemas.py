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


# -------------------------------------------------------------------- records
class RecordRef(BaseModel):
    id: str = Field(..., examples=["DOC-bbf46467532d59c7"])
    title: str = Field(..., examples=["关于开展2025-2026学年第二学期学生社团相关工作的通知"])
    url: str
    published_date: str | None = Field(None, examples=["2026-03-11"])


class AttachmentInfo(BaseModel):
    name: str = Field(..., examples=["附件1.华中师范大学学生社团相关工作立项申报书.docx"])
    url: str
    status: str = Field(..., examples=["可读"], description="采集/解析状态")
    has_text: bool = Field(..., description="原件是否已解析出正文")
    record_id: str | None = Field(None, description="附件对应的独立记录 ID（ATT-*）")
    title: str | None = Field(None, description="附件记录标题")
    parse_status: str | None = Field(None, examples=["可读"])


class SeriesMember(BaseModel):
    id: str
    title: str
    published_date: str | None
    is_latest: bool


class SeriesInfo(BaseModel):
    series_id: str = Field(..., examples=["SER-a7512ab905e6"])
    size: int = Field(..., examples=[2])
    latest_doc_id: str = Field(..., examples=["DOC-25aba9d9b7cd0f11"])
    members: list[SeriesMember]


class RecordRelations(BaseModel):
    parent: RecordRef | None = Field(None, description="所属父通知（附件记录才有）")
    orphan: bool = Field(
        False, description="附件且没有 parent_doc_id 时为 true，调用方需降级展示"
    )
    series: SeriesInfo | None = Field(None, description="跨年版本链")
    latest_in_series_doc_id: str | None = Field(
        None, description="版本链最新版指针（判断现行版用这个，不要用布尔标记）"
    )
    outbound_doc_ids: list[str] = Field(default_factory=list)
    outbound: list[RecordRef] = Field(default_factory=list)


class RecordDetail(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "DOC-004049c93f0b2308",
                    "title": "华中师范大学经管学院第四十二届学生会换届工作通知（含报名表与细则）",
                    "title_raw": "关于组织开展华中师范大学经济与工商管理学院第四十二届学生会换届工作的通知",
                    "summary": "经济与工商管理学院面向2024级、2025级本科生开展第四十二届学生会换届选拔……",
                    "content": "（正文 1505 字）",
                    "url": "https://econ.ccnu.edu.cn/info/1041/28229.htm",
                    "published_date": "2026-08-30",
                    "knowledge_pool": "core",
                    "doc_type": "notice",
                    "doc_type_refined": "notice",
                    "authority_tier": 2,
                    "visibility": "public",
                    "source": "经济与工商管理学院",
                    "host": "econ.ccnu.edu.cn",
                    "audience": ["本科生"],
                    "topic_tags": ["学生会换届", "组织选举", "学生骨干", "岗位招聘"],
                    "key_facts": ["报名截止时间为2026年9月5日中午12:00"],
                    "parse_status": None,
                    "content_hash": "…",
                    "attachments": [
                        {
                            "name": "附件三：…民主推荐表.docx",
                            "url": "https://econ.ccnu.edu.cn/system/_content/download.jsp?...",
                            "status": "可读",
                            "has_text": True,
                            "record_id": "ATT-ff07c6b1dfa15877ebe6",
                            "title": "…第四十二届学生会换届民主推荐表",
                            "parse_status": "可读",
                        }
                    ],
                    "relations": {
                        "parent": None,
                        "orphan": False,
                        "series": None,
                        "latest_in_series_doc_id": None,
                        "outbound_doc_ids": [],
                        "outbound": [],
                    },
                }
            ]
        }
    )

    id: str
    title: str
    title_raw: str
    summary: str
    content: str = Field(..., description="清洗后的完整正文（整份保存，不切块）")
    url: str
    published_date: str | None
    knowledge_pool: str
    doc_type: str
    doc_type_refined: str
    authority_tier: int
    visibility: str
    source: str
    host: str
    audience: list[str]
    topic_tags: list[str]
    key_facts: list[str]
    parse_status: str | None
    content_hash: str
    attachments: list[AttachmentInfo]
    relations: RecordRelations
