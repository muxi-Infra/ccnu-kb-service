from pydantic import BaseModel, ConfigDict, Field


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
    orphan: bool = Field(False, description="附件且没有 parent_doc_id 时为 true，调用方需降级展示")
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
                    "title": "华中师范大学经管学院第四十二届学生会换届工作通知",
                    "title_raw": "关于组织开展第四十二届学生会换届工作的通知",
                    "summary": "经管学院面向2024、2025级本科生开展第四十二届学生会换届选拔……",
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
