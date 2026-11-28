"""应用配置：全部来自环境变量（12-factor），启动即校验。"""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ccnu-kb-service"
    app_version: str = __version__
    app_mode: Literal["campus", "public"] = "campus"
    data_root: str = "/data"
    log_level: str = "INFO"

    postgres_dsn: str = "postgresql+psycopg://kb:kb@localhost:5432/kb"

    es_url: str = "http://localhost:9200"
    es_index_prefix: str = "ccnu"

    qdrant_url: str = "http://localhost:6333"

    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "kbadmin"
    minio_secret_key: str = "kbadmin123456"
    minio_secure: bool = False

    embedding_provider: Literal["stub", "openai", "dashscope"] = "stub"
    embedding_model: str = ""
    embedding_dim: int = 1024
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_batch_size: int = 10
    embedding_concurrency: int = 4
    dashscope_api_key: str = ""

    @property
    def allowed_visibility(self) -> tuple[str, ...]:
        """campus 视为校内授权环境，可检索 project；public 模式只放公开内容。"""
        if self.app_mode == "campus":
            return ("public", "project")
        return ("public",)

    @property
    def embedding_token(self) -> str:
        return self.embedding_api_key or self.dashscope_api_key

    @model_validator(mode="after")
    def _check_embedding(self) -> "Settings":
        if self.embedding_provider == "openai":
            missing = [
                name
                for name, value in (
                    ("EMBEDDING_BASE_URL", self.embedding_base_url),
                    ("EMBEDDING_API_KEY", self.embedding_token),
                    ("EMBEDDING_MODEL", self.embedding_model),
                )
                if not value
            ]
            if missing:
                raise ValueError(f"embedding provider=openai 缺少配置: {', '.join(missing)}")
        if self.embedding_provider == "dashscope" and not self.embedding_token:
            raise ValueError("embedding provider=dashscope 缺少 API key")
        if self.embedding_dim <= 0:
            raise ValueError("EMBEDDING_DIM 必须为正整数")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
