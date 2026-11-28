from fastapi import APIRouter, Depends

from app.api.deps import get_visibility
from app.core.errors import NotFoundError
from app.schemas.common import ErrorResponse
from app.schemas.records import RecordDetail
from app.services.records import get_record

router = APIRouter(tags=["records"])


@router.get(
    "/v1/records/{doc_id}",
    response_model=RecordDetail,
    summary="按 ID 读取完整记录",
    description=(
        "返回完整正文、附件清单、父通知、版本链与出链。\n\n"
        "**可见性与搜索一致**：不可见、已隔离或不存在的记录统一返回 404，避免泄露存在性。\n\n"
        "**附件**：每个附件带 `record_id`（已入库时）与 `parse_status`；"
        "附件本身没有 `parent_doc_id` 时 `relations.orphan=true`，调用方应降级展示。"
    ),
    responses={404: {"model": ErrorResponse, "description": "记录不存在或无权访问"}},
)
def read_record(doc_id: str, visibility: tuple[str, ...] = Depends(get_visibility)) -> RecordDetail:
    record = get_record(doc_id, visibility)
    if record is None:
        raise NotFoundError("记录不存在或当前无权访问", code="record_not_found")
    return record
