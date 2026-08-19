# Context Assessment

## Summary
- **Type**: Brownfield
- **Scope**: feature
- **Stack**: Python 3.12 / FastAPI / SQLite (SQLAlchemy Core)
- **Architecture**: Single-module monolith — flat route handlers with inline DB access
- **Feature**: Add merchant status webhooks, daily COD reconciliation with 20:00 BKK cutoff, and a finance reconciliation UI screen
- **Impact**: Extends existing — new endpoints, new tables, new background delivery logic; existing endpoints unchanged
- **Complexity**: High — 3 feature areas (webhooks, COD summary, finance screen), 2 integration points (merchant callbacks, timezone logic), strict backward compatibility
- **Recommendations**: Personas No, Units Yes (webhooks / COD / screen are independent domains), NFR No

## Project Overview
- **Type**: Brownfield
- **Assessment Date**: 2026-08-19T13:24:00Z

Thunder Express ParcelTrack service — a last-mile delivery API handling parcel intake, status updates, and COD collection recording. Three merchant platforms depend on the existing API contract. The service is undocumented; the original developer left.

## Technology Stack
- **Languages**: Python 3.12
- **Frameworks**: FastAPI 0.110+, Pydantic 2.6+
- **Build System**: pip + requirements.txt (no build step)
- **Testing**: pytest 8.0+ with httpx (FastAPI TestClient)
- **Database**: SQLite via SQLAlchemy 2.0+ Core (not ORM)
- **Infrastructure**: Local development only (no cloud deployment documented)
- **Server**: uvicorn 0.29+

## Patterns & Conventions

- **Architecture pattern**: Flat — all routes in `app/main.py`, all tables in `app/db.py`, no service layer
- **Data access**: SQLAlchemy Core tables with raw `engine.begin()` / `engine.connect()` in route handlers
- **API response format**: Plain dict — no envelope, no pagination
- **Error handling**: FastAPI `HTTPException` raised inline (404 only)
- **Authentication**: None
- **Validation**: Pydantic BaseModel at route level
- **Logging**: None (no logging configured)
- **Code style**: No linter config detected; snake_case throughout; type hints minimal
- **Naming conventions**: Table names plural lowercase; column names snake_case; endpoint paths RESTful (`/parcels/{id}/status`)
- **Timestamps**: Naive UTC ISO strings ending in `Z` (e.g., `2026-09-15T02:12:00Z`) — the service stores everything as UTC strings, not datetime objects
- **ID generation**: Sequential count-based (`TEX-2026-{count+1:06d}`) — race condition under concurrency

## Codebase Analysis

**Entry Points**:

| Entry Point | Type | Description |
|---|---|---|
| `app/main.py` | FastAPI app | `uvicorn app.main:app` — 5 endpoints |
| `seed_cod.py` | CLI script | Loads sample COD day from CSV into existing tables |

**Existing Endpoints**:

| Method | Path | Purpose |
|---|---|---|
| POST | `/parcels` | Create a parcel (generates sequential ID) |
| GET | `/parcels/{parcel_id}` | Get parcel with status history |
| PUT | `/parcels/{parcel_id}/status` | Update parcel status (no validation of transitions) |
| POST | `/parcels/{parcel_id}/cod` | Record COD collection |
| GET | `/riders/{rider_id}/parcels` | List parcels assigned to a rider |

**Database Schema** (3 tables):

| Table | Purpose | Key Columns |
|---|---|---|
| `parcels` | Core parcel record | id (PK), merchant_id, cod_amount (Float!), status, rider_id, created_at, updated_at |
| `status_history` | Append-only status log | id (auto), parcel_id, status, note, at |
| `cod_collections` | COD money recordings | id (auto), parcel_id, rider_id, amount (Float!), collected_at |

**Module Dependencies**:
```
app/main.py → app/db.py (imports engine, tables, init_db)
tests/test_parcels.py → app/main.py (imports app)
seed_cod.py → app/db.py (imports engine, tables, init_db)
```

**Key Abstractions**: None — no base classes, no middleware, no dependency injection. All logic is inline.

**Data Flow**:
```
HTTP request → FastAPI route handler → engine.begin()/connect() → SQLAlchemy Core execute → return dict
```

**Integration Points**:
- 3 merchant platforms poll `GET /parcels/{id}` (high frequency ~20 req/s combined)
- Rider mobile app calls `PUT /parcels/{id}/status` and `POST /parcels/{id}/cod`

**Known Technical Debt / Quirks** (flagged during assessment):

1. **Money stored as Float** — `cod_amount` in `parcels` and `amount` in `cod_collections` are `sa.Float`. New code MUST use integer satang. Existing columns cannot be altered (backward compat) but new columns/tables must not copy this.
2. **No status transition validation** — `PUT /status` accepts any string. The TODO comment says "rider app validates on their side" but this is unverified.
3. **Race condition in ID generation** — `count + 1` is not atomic; concurrent requests could generate duplicate IDs. Low risk at current volume but noted.
4. **No authentication** — all endpoints are public.
5. **Timestamps as strings** — no native datetime columns; timezone logic must parse these strings.

## Feature Impact

**Affected Areas**: Extends existing — 3 new feature domains added alongside

| Area | Impact | Reason |
|---|---|---|
| `app/main.py` | Extend | Hook webhook dispatch into `update_status`; add new COD/webhook endpoints |
| `app/db.py` | Extend | New tables: webhook_subscriptions, webhook_deliveries, cod_settlements |
| New: webhook delivery logic | New | Background retry with backoff, HMAC signing |
| New: COD reconciliation logic | New | 20:00 BKK cutoff, variance calculation, settlement marking |
| New: Finance screen | New | HTML page served by the API, no external dependencies |
| `tests/` | Extend | New tests for webhooks, COD summary; existing 3 tests must pass unmodified |

## Recommendations

- Story Count: High (8-12 stories across 3 feature areas)
- Domain Boundaries: Webhooks (registration + delivery), COD Reconciliation (summary + settlement), Finance UI (screen)
- User Types: Merchants (systems), Finance staff, Riders (existing — no changes)
- Integration Points: Merchant callback URLs, timezone conversion (Asia/Bangkok ↔ UTC)
- **Personas**: No — user types are clear from vision doc, no ambiguity to resolve
- **Units**: Yes — 3 independent feature domains with clear boundaries; can be designed and implemented in sequence
- **NFR**: No — performance/security requirements are straightforward (HMAC signing, retry backoff) and can be addressed inline

## Scope

- **Detected scope**: feature
- **Rationale**: Adding new capability (webhooks, COD reconciliation, finance screen) to an existing brownfield service. Keywords: "add", "implement", existing codebase.
- **Phases skipped**: None — full workflow

## Recommended Workflow

```
┌─────────────────────────────────────────────────────────────┐
│                    CR-2026-081 Workflow                       │
└─────────────────────────────────────────────────────────────┘

  ┌─────────┐    ┌──────────────┐    ┌───────────────┐
  │ Context │───▶│ Requirements │───▶│ Decomposition │
  │  (done) │    │              │    │  (3 units)    │
  └─────────┘    └──────────────┘    └───────────────┘
                                            │
                        ┌───────────────────┼───────────────────┐
                        ▼                   ▼                   ▼
                 ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
                 │  Webhooks   │    │     COD      │    │   Finance   │
                 │Design→Tasks │    │Design→Tasks  │    │Design→Tasks │
                 │→Implement   │    │→Implement    │    │→Implement   │
                 └─────────────┘    └─────────────┘    └─────────────┘
                        │                   │                   │
                        └───────────────────┼───────────────────┘
                                            ▼
                                   ┌─────────────────┐
                                   │  Build & Test   │
                                   └─────────────────┘
```

## External References

| Source | Type | What was used |
|---|---|---|
| `vision-document.md` | Business context | Feature scope, constraints, success metrics |
| `change-request.md` | Requirements input | CR-2026-081 verbatim requirements, acceptance snapshot |
| `technical-environment.md` | Technical constraints | Hard rules, prohibited tech, screen rules |
| `expected-cod-summary.csv` | Test data | Ground truth for COD summary endpoint |
| `merchants.csv` | Configuration data | 3 merchants with callback URLs and secrets |
| `sample-cod-day.csv` | Test data | 31 deliveries spanning the 20:00 BKK cutoff |
