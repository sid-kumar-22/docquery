from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Production Multi-Tenant RAG API"
    database_url: str = "postgresql+psycopg://rag:rag@localhost:5432/rag"
    admin_api_token: str = ""
    local_mode: bool = False
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    openai_chat_model: str = "gpt-4o-mini"
    max_upload_bytes: int = 5 * 1024 * 1024
    max_chunks_per_document: int = 500
    retrieval_top_k: int = 5
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
EMBEDDING_DIMENSIONS = 1536

