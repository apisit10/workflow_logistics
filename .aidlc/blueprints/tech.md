# Tech

## Summary
Python 3.12 / FastAPI / SQLite (SQLAlchemy Core). Single-process monolith with no service layer. No auth, no logging, no CI/CD.

## Stack
- **Languages**: Python 3.12
- **Frameworks**: FastAPI 0.110+, Pydantic 2.6+
- **Build System**: None (pip install + direct run)
- **Package Manager**: pip with requirements.txt
- **Testing**: pytest 8.0+ with httpx (FastAPI TestClient)
- **Database**: SQLite via SQLAlchemy 2.0+ Core
- **Server**: uvicorn 0.29+

## Architecture
- **Pattern**: Single-module flat monolith — no layers, no separation of concerns
- **API Style**: REST (resource-oriented paths, standard HTTP methods)

## Infrastructure
- **Cloud Provider**: None (local development only)
- **Compute**: Local process (uvicorn)
- **Database**: SQLite file (`parceltrack.db`)
- **IaC Tool**: None

## Patterns & Conventions
- **Architecture pattern**: Flat — routes in `app/main.py`, tables in `app/db.py`, no service/repository layer
- **Data access**: SQLAlchemy Core with `engine.begin()` / `engine.connect()` directly in route handlers
- **API response format**: Plain dict (no envelope pattern)
- **Error handling**: `HTTPException(404)` inline — no custom exceptions, no error middleware
- **Authentication**: None
- **Validation**: Pydantic BaseModel at route level (minimal)
- **Logging**: None configured
- **Code style**: No linter config; snake_case; type hints minimal (`str | None`)
- **Naming conventions**: Tables plural lowercase, columns snake_case, endpoints RESTful
- **Timestamp format**: Naive UTC ISO string + "Z" suffix (e.g., `2026-09-15T02:12:00Z`)
- **ID generation**: Count-based sequential (`TEX-2026-{count+1:06d}`)

## Environment Configuration
- **Config approach**: Hardcoded (SQLite path in source, no env vars)
- **Environments**: Development only
- **Secrets management**: None (webhook secrets will be stored in DB per merchant)

## CI/CD Pipeline
- **Tool**: None
- **Stages**: N/A
- **Deploy target**: N/A

## Dependency Management
- **Lockfile**: None (requirements.txt with >= ranges)
- **Version strategy**: Minimum version pins
- **Monorepo tooling**: N/A

## Known Technical Debt

- **Float money columns** — `parcels.cod_amount` and `cod_collections.amount` are `sa.Float`. New code must use integer satang. Cannot alter existing columns (backward compat).
- **No status transition validation** — PUT /status accepts any string. Risk: invalid states entered by buggy callers.
- **Race condition in ID generation** — SELECT count + INSERT is not atomic. Low practical risk at current volume.
- **No authentication** — all endpoints public. Out of scope for this CR.
- **No logging** — no observability for debugging webhook delivery failures.
- **Hardcoded DB path** — not configurable via environment.
