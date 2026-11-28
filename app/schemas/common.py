"""通用 schema。"""

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    code: str = Field(..., examples=["invalid_cursor"], description="机器可读错误码")
    message: str = Field(..., examples=["游标失效或查询条件已变化"], description="人类可读说明")
    request_id: str = Field(..., examples=["9f2c1a4b7e10"], description="用于日志排查")
