"""数据访问层：只在这里写 SQL / ORM 查询，服务层不直接拼查询。"""

from app.db.repositories import chunks, documents

__all__ = ["chunks", "documents"]
