# DocQuery

**[Try the live demo](https://sid-kumar-22.github.io/docquery/)** — Search the sample handbook or choose your own text file. The demo runs in your browser without signing in.

![Handbook query with cited answer](DocQuery-demo.png)

A starter API for indexing organization-specific documents and answering questions with retrieved passages. Each customer receives an API key. Every document list, delete, and vector search is constrained to that key's tenant.

## What it does

1. An administrator creates a tenant and receives a one-time API key.
2. A tenant uploads a `.txt`, `.md`, or text-based `.pdf` file.
3. The API extracts text, chunks it, creates embeddings, and stores the chunks in PostgreSQL with pgvector.
4. A tenant asks a question. The API retrieves the closest chunks for that tenant only, then asks the configured model to answer from those sources.
5. The streaming endpoint sends source citations first, followed by answer tokens as Server-Sent Events.

## Requirements

- Docker with Docker Compose
- For free local retrieval, set `LOCAL_MODE=true` in `.env`. For generated answers, use an OpenAI API key (or an OpenAI-compatible provider) with access to the configured embedding and chat models
- A long random admin token

## Start locally

```bash
cp .env.example .env
```

Edit `.env`: replace `ADMIN_API_TOKEN` with a secret of at least 32 characters and choose `LOCAL_MODE=true` or set `OPENAI_API_KEY`. Then run:

```bash
docker compose up --build
```

The API is at `http://localhost:8000`; interactive API docs are at `http://localhost:8000/docs`. The first startup runs the Alembic database migration. PostgreSQL data persists in the `postgres_data` Docker volume.

## Create a tenant

The admin token provisions tenants. The returned API key is shown once; save it securely.

```bash
curl -X POST http://localhost:8000/v1/tenants \
  -H 'Content-Type: application/json' \
  -H 'X-Admin-Token: YOUR_ADMIN_API_TOKEN' \
  -d '{"name":"Acme","key_label":"backend"}'
```

The response includes `tenant_id` and `api_key`.

Create an additional key for rotation or another service using `POST /v1/tenants/{tenant_id}/api-keys` with JSON `{"label":"worker-2"}` and the admin token. Revoke a key with `DELETE /v1/tenants/{tenant_id}/api-keys/{key_id}`. Revocation takes effect on the next request.

## Upload a document

```bash
curl -X POST http://localhost:8000/v1/documents \
  -H 'X-API-Key: YOUR_TENANT_API_KEY' \
  -F 'file=@handbook.pdf' \
  -F 'title=Employee Handbook'
```

List documents with `GET /v1/documents`; delete a document with `DELETE /v1/documents/{document_id}`. Both operations require the tenant API key and are scoped to that tenant.

## Ask a question

Non-streaming JSON response:

```bash
curl -X POST http://localhost:8000/v1/query \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: YOUR_TENANT_API_KEY' \
  -d '{"question":"How many vacation days do employees receive?","top_k":5}'
```

Stream tokens and sources as Server-Sent Events:

```bash
curl -N -X POST http://localhost:8000/v1/query/stream \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: YOUR_TENANT_API_KEY' \
  -d '{"question":"How many vacation days do employees receive?"}'
```

The stream emits a `sources` event with citation metadata, then `token` events, and finally `done`. A model provider failure after streaming starts is sent as an `error` event.

## Configuration

See `.env.example` for all settings. `OPENAI_BASE_URL` may be set for an OpenAI-compatible provider. The vector column currently expects 1536-dimensional embeddings, matching the default `text-embedding-3-small` model. If you choose a different embedding dimension, update the schema migration and model constant together, then migrate/rebuild the database.

## API overview

| Method | Path | Purpose | Authentication |
|---|---|---|---|
| `GET` | `/health/live` | Process liveness | none |
| `GET` | `/health/ready` | Database readiness | none |
| `POST` | `/v1/tenants` | Provision a tenant and key | `X-Admin-Token` |
| `POST` | `/v1/tenants/{id}/api-keys` | Create an additional tenant key | `X-Admin-Token` |
| `DELETE` | `/v1/tenants/{id}/api-keys/{key_id}` | Revoke a tenant key | `X-Admin-Token` |
| `POST` | `/v1/documents` | Upload and index a document | `X-API-Key` |
| `GET` | `/v1/documents` | List this tenant's documents | `X-API-Key` |
| `DELETE` | `/v1/documents/{id}` | Delete this tenant's document | `X-API-Key` |
| `POST` | `/v1/query` | Retrieve and answer | `X-API-Key` |
| `POST` | `/v1/query/stream` | Retrieve and stream answer | `X-API-Key` |

## Before a public production deployment

This is a working service foundation, not a complete hosted SaaS setup. Put it behind TLS and a managed secret store; replace the sample database credentials; configure backups and restore drills; add request rate limits and usage quotas; monitor provider/database health; and review data retention, malware scanning, and tenant key rotation requirements for your users. Scale the API and database independently after measuring workload.


## Free local mode

Set `LOCAL_MODE=true` in `.env` to use local word matching and return a cited passage. No provider account or model download is required. Run `docker compose up -d --build api` after changing the setting. Re-upload documents when switching modes because their vectors use different representations.
