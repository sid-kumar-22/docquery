import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.documents import extract_text, read_upload, split_into_chunks
from app.models import ApiKey, Chunk, Document, Tenant
from app.rag import answer_question, embed_texts, retrieve_chunks, stream_answer
from app.schemas import ApiKeyCreate, ApiKeyCreated, Citation, DocumentCreated, DocumentSummary, QueryRequest, QueryResponse, TenantCreate, TenantCreated
from app.security import create_api_key, require_admin_token, require_tenant

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # The database schema is managed by Alembic before the server starts.
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Tenant-isolated document retrieval and streamed AI answers.",
    lifespan=lifespan,
)


@app.get("/health/live", tags=["health"])
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def ready(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post(
    "/v1/tenants",
    response_model=TenantCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["admin"],
    dependencies=[Depends(require_admin_token)],
)
def create_tenant(payload: TenantCreate, db: Session = Depends(get_db)) -> TenantCreated:
    tenant = Tenant(name=payload.name)
    raw_key, key_hash = create_api_key()
    tenant.api_keys.append(ApiKey(key_hash=key_hash, label=payload.key_label))
    db.add(tenant)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A tenant with this name already exists.") from exc
    db.refresh(tenant)
    return TenantCreated(tenant_id=tenant.id, name=tenant.name, api_key=raw_key)


@app.post(
    "/v1/tenants/{tenant_id}/api-keys",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["admin"],
    dependencies=[Depends(require_admin_token)],
)
def create_tenant_api_key(
    tenant_id: int,
    payload: ApiKeyCreate,
    db: Session = Depends(get_db),
) -> ApiKeyCreated:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    raw_key, key_hash = create_api_key()
    api_key = ApiKey(tenant_id=tenant.id, key_hash=key_hash, label=payload.label)
    db.add(api_key)
    db.commit()
    db.refresh(api_key)
    return ApiKeyCreated(tenant_id=tenant.id, key_id=api_key.id, label=api_key.label, api_key=raw_key)


@app.delete(
    "/v1/tenants/{tenant_id}/api-keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["admin"],
    dependencies=[Depends(require_admin_token)],
)
def revoke_tenant_api_key(tenant_id: int, key_id: int, db: Session = Depends(get_db)) -> Response:
    api_key = db.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == tenant_id))
    if api_key is None:
        raise HTTPException(status_code=404, detail="API key not found for this tenant.")
    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/v1/documents",
    response_model=DocumentCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=255),
    tenant: Tenant = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> DocumentCreated:
    source_filename = (file.filename or "upload.txt").replace("\\", "/").split("/")[-1][:255]
    file_bytes = await read_upload(file, settings.max_upload_bytes)
    text_content = extract_text(source_filename, file_bytes)
    chunks = split_into_chunks(text_content)
    if len(chunks) > settings.max_chunks_per_document:
        raise HTTPException(
            status_code=413,
            detail=f"Document creates {len(chunks)} chunks; maximum is {settings.max_chunks_per_document}.",
        )
    vectors = embed_texts(chunks)

    document = Document(
        id=str(uuid.uuid4()),
        tenant_id=tenant.id,
        title=((title or "").strip() or source_filename)[:255],
        source_filename=source_filename,
    )
    document.chunks = [
        Chunk(chunk_index=index, content=chunk, embedding=vector)
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    ]
    db.add(document)
    db.commit()
    db.refresh(document)
    return DocumentCreated(
        id=document.id,
        title=document.title,
        source_filename=document.source_filename,
        created_at=document.created_at,
        chunk_count=len(document.chunks),
    )


@app.get("/v1/documents", response_model=list[DocumentSummary], tags=["documents"])
def list_documents(tenant: Tenant = Depends(require_tenant), db: Session = Depends(get_db)) -> list[DocumentSummary]:
    rows = db.execute(
        select(Document, func.count(Chunk.id).label("chunk_count"))
        .outerjoin(Chunk, Chunk.document_id == Document.id)
        .where(Document.tenant_id == tenant.id)
        .group_by(Document.id)
        .order_by(Document.created_at.desc())
    ).all()
    return [
        DocumentSummary(
            id=document.id,
            title=document.title,
            source_filename=document.source_filename,
            created_at=document.created_at,
            chunk_count=chunk_count,
        )
        for document, chunk_count in rows
    ]


@app.delete("/v1/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["documents"])
def delete_document(
    document_id: str,
    tenant: Tenant = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> Response:
    document = db.scalar(select(Document).where(Document.id == document_id, Document.tenant_id == tenant.id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    db.delete(document)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _query_context(request: QueryRequest, tenant: Tenant, db: Session) -> tuple[list[Chunk], list[Citation]]:
    top_k = request.top_k or settings.retrieval_top_k
    return retrieve_chunks(db, tenant, request.question.strip(), top_k)


@app.post("/v1/query", response_model=QueryResponse, tags=["query"])
def query(
    request: QueryRequest,
    tenant: Tenant = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> QueryResponse:
    chunks, citations = _query_context(request, tenant, db)
    answer = answer_question(request.question.strip(), chunks, citations)
    return QueryResponse(answer=answer, citations=citations)


@app.post("/v1/query/stream", tags=["query"])
def query_stream(
    request: QueryRequest,
    tenant: Tenant = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    question = request.question.strip()
    chunks, citations = _query_context(request, tenant, db)
    db.close()

    def events():
        citation_data = [citation.model_dump(mode="json") for citation in citations]
        yield f"event: sources\ndata: {json.dumps(citation_data, ensure_ascii=False)}\n\n"
        yield from stream_answer(question, chunks, citations)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

