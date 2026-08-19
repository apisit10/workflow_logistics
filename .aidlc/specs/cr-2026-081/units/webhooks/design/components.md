# Components — Webhooks

## Module: app/webhooks.py

New module containing all webhook logic. Registered as a FastAPI APIRouter included in the main app.

### Components

#### WebhookRouter (APIRouter)
- **Responsibility**: HTTP endpoint handlers for subscription management and delivery log queries
- **Endpoints**: POST /webhooks/subscriptions, GET /webhooks/subscriptions/{merchant_id}, GET /webhooks/deliveries
- **Dependencies**: db.engine, webhook_subscriptions table, webhook_deliveries table

#### dispatch_webhook(parcel_id, status, merchant_id, background_tasks)
- **Responsibility**: Create webhook event, store delivery record, fire async delivery task
- **Called by**: update_status handler in main.py (via BackgroundTasks)
- **Logic**:
  1. Look up active subscription for merchant_id
  2. If no subscription → return (no-op)
  3. Generate event_id (UUID4)
  4. Build payload: {event_id, parcel_id, status, timestamp, merchant_id}
  5. Insert delivery record (state=pending)
  6. Fire `attempt_delivery` as background task

#### attempt_delivery(delivery_id)
- **Responsibility**: Make HTTP POST to merchant callback with signed payload
- **Logic**:
  1. Read delivery record
  2. Update state → `attempting`
  3. Sign payload with HMAC-SHA256 using merchant secret
  4. POST to callback_url with X-Tex-Signature header
  5. If 2xx → update state=`delivered`, set delivered_at
  6. If non-2xx or connection error → increment attempts
     - If attempts < max_attempts → update state=`retrying`, calculate next_attempt_at (exponential backoff), schedule retry
     - If attempts >= max_attempts → update state=`failed`, set failed_at
  7. Record last_http_status and last_error

#### retry_pending_deliveries()
- **Responsibility**: On startup, re-queue any deliveries stuck in pending or retrying state
- **Called by**: FastAPI lifespan event (startup)
- **Logic**:
  1. SELECT * FROM webhook_deliveries WHERE state IN ('pending', 'retrying') AND attempts < max_attempts
  2. For each: schedule attempt_delivery with appropriate delay

#### compute_signature(payload_bytes, secret)
- **Responsibility**: HMAC-SHA256 signing utility
- **Returns**: `sha256=<hex>`

## Module: app/db.py (extended)

Add two new table definitions:
- `webhook_subscriptions` — see data-model.md
- `webhook_deliveries` — see data-model.md

Existing `init_db()` unchanged — `metadata.create_all()` picks up new tables automatically.

## Module: app/main.py (modified)

**Changes** (minimal, additive):
1. Import and include the webhook router: `app.include_router(webhook_router)`
2. In `update_status` handler: after the DB write, call `dispatch_webhook` via `BackgroundTasks`
3. Add startup event to call `retry_pending_deliveries()`

**Existing behavior preserved**: Response shape, status codes, and timing of `update_status` are unchanged. The background task fires after the response is returned.

## Retry Backoff Schedule

| Attempt | Delay (seconds) | Cumulative Wait |
|---|---|---|
| 1 (initial) | 0 (immediate) | 0s |
| 2 | 10 | 10s |
| 3 | 30 | 40s |
| 4 | 90 | 130s |
| 5 | 270 | 400s |

Formula: `delay = 10 * (3 ** (attempt - 2))` for attempt >= 2. First attempt is immediate.

## Dependencies (Python stdlib + existing)

- `uuid` — event ID generation
- `hashlib`, `hmac` — HMAC-SHA256 signing
- `json` — payload serialization
- `asyncio` — sleep for retry delays
- `httpx` — async HTTP client for webhook delivery (already in requirements.txt)
- `logging` — structured log output
