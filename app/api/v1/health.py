from fastapi import APIRouter, Response

from app.schemas.health import HealthResponse, ReadyzResponse
from app.services.health import check_all

router = APIRouter(tags=["health"])


@router.get(
    "/v1/healthz",
    response_model=HealthResponse,
    summary="存活探针",
    description="进程能响应即返回 200，不检查外部依赖。供容器编排的 liveness 使用。",
)
def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/v1/readyz",
    response_model=ReadyzResponse,
    summary="就绪探针",
    description=(
        "逐项检查 PostgreSQL、Elasticsearch、Qdrant、MinIO 与交付包目录，"
        "全部可用返回 200，任一失败返回 503 并给出具体原因。"
    ),
    responses={503: {"description": "至少一个依赖不可用"}},
)
def readyz(response: Response) -> ReadyzResponse:
    result = check_all()
    if not result["ok"]:
        response.status_code = 503
    return ReadyzResponse(**result)
