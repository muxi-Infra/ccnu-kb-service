from fastapi import APIRouter, Body, HTTPException

from app.api.schemas import ErrorResponse, SearchRequest, SearchResponse
from app.services.search import InvalidCursor, search

router = APIRouter(tags=["search"])


@router.post(
    "/v1/search",
    response_model=SearchResponse,
    summary="混合检索（BM25 + 向量）",
    description=(
        "BM25（ES + IK）与稠密向量（Qdrant）双路召回后做 RRF 融合。\n\n"
        "**可见性由服务端决定**：客户端不能传 visibility；"
        "campus 模式返回 public + project，public 模式只返回 public，"
        "个人名单类隔离内容永不进入结果。\n\n"
        "**默认只查 core 池**，可多选 core / academic / news_archive / publicity。"
    ),
    responses={
        400: {"model": ErrorResponse, "description": "参数错误或游标失效"},
        503: {"model": ErrorResponse, "description": "检索依赖不可用"},
    },
)
def search_endpoint(
    req: SearchRequest = Body(
        ...,
        openapi_examples={
            "转专业": {
                "summary": "硬约束 + 自然语言",
                "value": {
                    "q": "跨学院转专业怎么申请",
                    "keywords": {"all": ["转专业"], "any": ["报名", "申请"]},
                    "pools": ["core"],
                    "page_size": 10,
                },
            },
            "拟录取公示": {
                "summary": "显式查询隔离池",
                "value": {
                    "q": "2025年硕士研究生拟录取名单公示",
                    "pools": ["publicity"],
                    "page_size": 5,
                },
            },
            "只给关键词": {
                "summary": "不提供 q，只做布尔筛选",
                "value": {
                    "keywords": {"all": ["转专业"], "exclude": ["博士"]},
                    "page_size": 5,
                },
            },
        },
    ),
) -> SearchResponse:
    try:
        return search(req)
    except InvalidCursor as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_cursor", "message": "游标失效或查询条件已变化"},
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail={"code": "search_unavailable", "message": str(exc)[:200]},
        ) from exc
