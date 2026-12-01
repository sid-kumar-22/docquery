from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    key_label: str = Field(default="default", min_length=1, max_length=100)

    @field_validator("name", "key_label")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank.")
        return value


class TenantCreated(BaseModel):
    tenant_id: int
    name: str
    api_key: str
    message: str = "Store this API key now. It will not be shown again."


class ApiKeyCreate(BaseModel):
    label: str = Field(default="default", min_length=1, max_length=100)

    @field_validator("label")
    @classmethod
    def label_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Key label cannot be blank.")
        return value


class ApiKeyCreated(BaseModel):
    tenant_id: int
    key_id: int
    label: str
    api_key: str
    message: str = "Store this API key now. It will not be shown again."


class DocumentSummary(BaseModel):
    id: str
    title: str
    source_filename: str
    created_at: datetime
    chunk_count: int


class DocumentCreated(DocumentSummary):
    pass


class Citation(BaseModel):
    source_id: str
    document_id: str
    title: str
    chunk_index: int
    score: float
    excerpt: str


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question cannot be blank.")
        return value


class QueryResponse(BaseModel):
    answer: str
    citations: list[Citation]

