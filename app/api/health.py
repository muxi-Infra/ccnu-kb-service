from fastapi import APIRouter, Response

from app.services.health import check_all

router = APIRouter()


@router.get("/v1/healthz")
def healthz() -> dict:
    """存活探针：进程能响应即返回 200。"""
    return {"status": "ok"}


@router.get("/v1/readyz")
def readyz(response: Response) -> dict:
    """就绪探针：逐个检查依赖，任一失败返回 503。"""
    result = check_all()
    if not result["ok"]:
        response.status_code = 503
    return result
