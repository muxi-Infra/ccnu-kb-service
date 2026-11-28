from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全部配置来自环境变量（12-factor），容器内外一致。"""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "ccnu-kb-service"
    app_mode: str = "campus"  # campus | public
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

    embedding_provider: str = "stub"  # stub | openai | dashscope
    embedding_model: str = "text-embedding-v3"
    embedding_dim: int = 1024
    embedding_base_url: str = ""  # 千问平台接口地址，如 https://xxx/v1
    embedding_api_key: str = ""   # 平台 API Key
    embedding_batch_size: int = 10
    embedding_concurrency: int = 4
    dashscope_api_key: str = ""

    @property
    def allowed_visibility(self) -> tuple[str, ...]:
        """campus 视为校内授权环境，可检索 project；public 模式只放公开内容。"""
        if self.app_mode == "campus":
            return ("public", "project")
        return ("public",)


@lru_cache
def get_settings() -> Settings:
    return Settings()
