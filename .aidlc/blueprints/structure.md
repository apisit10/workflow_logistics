# Structure

## Summary
Single-repo Python project. Source in `starter-code/app/`, tests in `starter-code/tests/`, data files at workspace root. Entry point: `uvicorn app.main:app`.

## Repository
- **Type**: Single repo
- **Root**: `starter-code/` contains the service; workspace root contains project docs and data files

## Key Directories

| Directory | Purpose | Key Contents |
|---|---|---|
| `starter-code/` | Service root (run commands from here) | requirements.txt, seed_cod.py |
| `starter-code/app/` | Application source | main.py (routes), db.py (schema), __init__.py |
| `starter-code/tests/` | Test suite | test_parcels.py (3 baseline tests), __init__.py |
| (workspace root) | Project docs + data | vision-document.md, change-request.md, CSVs, webhook_receiver.py |

## Key Files

| File | Purpose | Notes |
|---|---|---|
| `starter-code/app/main.py` | All route handlers (5 endpoints) | Will be extended with new endpoints |
| `starter-code/app/db.py` | SQLAlchemy Core table definitions + init_db() | Will be extended with new tables |
| `starter-code/requirements.txt` | Python dependencies | fastapi, uvicorn, sqlalchemy, pydantic, pytest, httpx |
| `starter-code/seed_cod.py` | Loads sample-cod-day.csv into DB | Idempotent; does NOT modify schema |
| `webhook_receiver.py` | Test merchant webhook receiver | Standard library only; verifies HMAC signatures |
| `merchants.csv` | 3 merchants with callback URLs + secrets | M-100, M-113, M-121 |
| `sample-cod-day.csv` | 31 deliveries spanning 20:00 BKK cutoff | Test data for COD reconciliation |
| `expected-cod-summary.csv` | Ground truth for COD summary (2 days) | Must match GET /cod/summary exactly |

## Entry Points

| Entry | Type | Description |
|---|---|---|
| `uvicorn app.main:app` | API server | FastAPI application, default port 8000 |
| `python seed_cod.py ../sample-cod-day.csv` | CLI seeder | Populates DB with test COD data |
| `python -m pytest` | Test runner | 3 baseline tests (must always pass) |
| `python webhook_receiver.py` | Test tool | Simulates merchant webhook endpoint |

## Module Dependencies
```
app/main.py
  └── app/db.py (engine, metadata, parcels, status_history, cod_collections, init_db)

tests/test_parcels.py
  └── app/main.py (app)

seed_cod.py
  └── app/db.py (engine, parcels, status_history, cod_collections, init_db)
```

## Data Flow
```
HTTP Request
  → FastAPI route handler (app/main.py)
    → engine.begin() or engine.connect()
      → SQLAlchemy Core execute (INSERT/SELECT/UPDATE)
        → SQLite file (parceltrack.db)
    → return dict (JSON serialized by FastAPI)
```

## Key Abstractions
None — no base classes, no middleware, no shared utilities. All logic inline in handlers.

## Test Organization
- **Location**: `starter-code/tests/`
- **Types**: Integration tests using FastAPI TestClient
- **Utilities**: `_create()` helper in test file
- **Coverage**: 3 tests covering create, get, status update, and 404
- **Run command**: `python -m pytest` (from `starter-code/`)

## Build & Deploy
- **Build output**: None (interpreted Python)
- **Container**: None
- **Deploy target**: Local only (uvicorn direct)
