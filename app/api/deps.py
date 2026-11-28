"""FastAPI 依赖。"""

from app.core.config import Settings, get_settings


def get_visibility() -> tuple[str, ...]:
    """当前环境允许的可见性集合；客户端无法覆盖。"""
    return get_settings().allowed_visibility


def get_app_settings() -> Settings:
    return get_settings()
