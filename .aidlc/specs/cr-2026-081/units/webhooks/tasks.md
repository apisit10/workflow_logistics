# Tasks — Webhooks Unit

## Summary
- **Total Tasks**: 7 across 6 phases
- **Execution**: Sequential (single wave)
- **Coverage**: 5 components, 2 tables, 3 new endpoints + 1 modified
- **Testing**: Integration tests with mocked httpx
- **Strategy**: By component, test-after, single-concern

---

## Phase 1: Data Model

- [x] 1. Add webhook tables to db.py
  - Add `webhook_subscriptions` table definition (id, merchant_id UNIQUE, callback_url, secret, active, created_at, updated_at)
  - Add `webhook_deliveries` table definition (id, event_id, merchant_id, parcel_id, status, payload, state, attempts, max_attempts, next_attempt_at, last_http_status, last_error, created_at, delivered_at, failed_at)
  - Existing `init_db()` with `metadata.create_all()` picks up new tables automatically
  - **Files**: `app/db.py`
  - **Ref**: design/data-model.md
  - **Stories**: US-001, US-002, US-003, US-004

---

## Phase 2: Subscription API

- [x] 2. Create webhook module with subscription endpoints
  - Create `app/webhooks.py` with FastAPI APIRouter
  - Add Pydantic models: `SubscriptionIn(merchant_id, callback_url, secret)`
  - Implement `POST /webhooks/subscriptions` — upsert (201 if new, 200 if existing)
  - Implement `GET /webhooks/subscriptions/{merchant_id}` — return subscription (exclude secret), 404 if missing
  - Register router in `app/main.py`: `app.include_router(webhook_router)`
  - **Files**: `app/webhooks.py` (new), `app/main.py` (add include_router)
  - **Ref**: design/api-spec.md, design/components.md § WebhookRouter
  - **Stories**: US-001

---

## Phase 3: Dispatch and Signing

- [x] 3. Implement webhook dispatch with HMAC signing
  - Implement `compute_signature(payload: dict, secret: str) -> str` — HMAC-SHA256, returns `sha256=<hex>`
  - Use deterministic JSON: `json.dumps(payload, separators=(",",":"), sort_keys=True)`
  - Implement `dispatch_webhook(parcel_id, status, merchant_id)`:
    - Look up active subscription for merchant_id
    - If none → return (no-op)
    - Generate event_id (UUID4)
    - Build payload: {event_id, parcel_id, status, timestamp (now()), merchant_id}
    - Insert webhook_deliveries row (state="pending")
    - Fire `attempt_delivery` as asyncio background task
  - Implement `attempt_delivery(delivery_id)`:
    - Update state → "attempting"
    - Sign payload, POST to callback_url with X-Tex-Signature header (httpx async, timeout=10s)
    - If 2xx → state="delivered", set delivered_at
    - If fail → increment attempts, set last_http_status/last_error
      - If attempts < 5 → state="retrying", calculate next_attempt_at, schedule retry via asyncio.sleep
      - If attempts >= 5 → state="failed", set failed_at
  - **Files**: `app/webhooks.py`
  - **Ref**: design/components.md § dispatch_webhook, attempt_delivery, compute_signature; design/api-spec.md § Signature Computation
  - **Stories**: US-002, US-003

---

## Phase 4: Integration with Status Update

- [x] 4. Hook webhook dispatch into existing update_status handler
  - Add `BackgroundTasks` parameter to `update_status` handler
  - After DB write and before return: `background_tasks.add_task(dispatch_webhook, parcel_id, body.status, row["merchant_id"])`
  - Response shape and timing unchanged — background task fires after response sent
  - Add FastAPI lifespan context manager for startup recovery:
    - On startup: call `retry_pending_deliveries()` which re-queues deliveries with state IN ('pending', 'retrying')
  - **Files**: `app/main.py`
  - **Ref**: design/integration.md
  - **Stories**: US-002, US-003

---

## Phase 5: Delivery Log

- [x] 5. Implement delivery log query endpoint
  - Implement `GET /webhooks/deliveries?merchant_id={id}&parcel_id={id}` (parcel_id optional)
  - Return list of delivery records: event_id, parcel_id, merchant_id, status, state, attempts, last_http_status, created_at, delivered_at, failed_at
  - Filter by merchant_id (required), optionally by parcel_id
  - **Files**: `app/webhooks.py`
  - **Ref**: design/api-spec.md § GET /webhooks/deliveries
  - **Stories**: US-004

---

## Phase 6: Tests

- [x] 6. Write integration tests for webhook functionality ✅ (verified 2026-08-20 — 21 passed, 0 failed)
  - Create `tests/test_webhooks.py` ✅ (18 test cases)
  - Test subscription creation (POST, 201) ✅
  - Test subscription update (POST same merchant_id, 200) ✅
  - Test subscription get (GET, 200 + 404) ✅
  - Test webhook dispatch on status update (mock httpx.AsyncClient to capture POST) ✅
  - Test HMAC signature computation (known input → known output) ✅
  - Test delivery log query (GET /webhooks/deliveries) ✅
  - Test retry behavior (mock httpx returning 500, verify attempts increment and state transitions) ✅
  - Verify all 3 existing tests still pass unmodified ✅
  - Added `tests/conftest.py` — session-scoped fixture wipes webhook tables so the persistent DB can't leave a stale subscription that makes update_status fire a real webhook and hang
  - **Files**: `tests/test_webhooks.py` (new), `tests/conftest.py` (new)
  - **Ref**: design/components.md, design/api-spec.md
  - **Stories**: US-001, US-002, US-003, US-004

- [ ] 7. Verify backward compatibility
  - Run `python -m pytest` — all existing tests must pass ✅ (verified 2026-08-20)
  - Verify `POST /parcels` response shape unchanged ✅
  - Verify `GET /parcels/{id}` response shape unchanged ✅
  - Verify `PUT /parcels/{id}/status` response shape unchanged (only side effect added) ✅
  - **Files**: `tests/test_parcels.py` (read-only verification)
  - **Ref**: requirements.md § Non-Functional Notes
  - **Stories**: All (backward compat constraint)

---

## Requirements Coverage

| Story | Tasks |
|---|---|
| US-001 | T1 (tables), T2 (subscription endpoints), T6 (tests) |
| US-002 | T1 (tables), T3 (dispatch+signing), T4 (integration), T6 (tests) |
| US-003 | T3 (retry logic), T4 (startup recovery), T6 (tests) |
| US-004 | T1 (tables), T5 (delivery log endpoint), T6 (tests) |

## Design Coverage

| Component | Task |
|---|---|
| webhook_subscriptions table | T1 |
| webhook_deliveries table | T1 |
| WebhookRouter (subscriptions) | T2 |
| dispatch_webhook | T3 |
| attempt_delivery | T3 |
| compute_signature | T3 |
| retry_pending_deliveries | T4 |
| DeliveryLogRouter | T5 |
| update_status integration | T4 |

## File Ownership

| File | Tasks |
|---|---|
| `app/db.py` | T1 |
| `app/webhooks.py` | T2, T3, T5 |
| `app/main.py` | T2 (include_router), T4 (BackgroundTasks + lifespan) |
| `tests/test_webhooks.py` | T6 |
