# Implementation Plan — Webhooks

## File Changes

### Modified Files

| File | Changes |
|---|---|
| `starter-code/app/db.py` | Add `webhook_subscriptions` and `webhook_deliveries` table definitions |
| `starter-code/app/main.py` | Add BackgroundTasks param to update_status, call dispatch_webhook, add lifespan for retry recovery, include webhook router |

### New Files

| File | Purpose |
|---|---|
| `starter-code/app/webhooks.py` | All webhook logic: router, dispatch, retry, signing |
| `starter-code/tests/test_webhooks.py` | Integration tests for webhook endpoints and dispatch |

## Implementation Sequence

### Step 1: Data Model (db.py)
Add table definitions for `webhook_subscriptions` and `webhook_deliveries` to `app/db.py`. Tables are created by `metadata.create_all()` in existing `init_db()`.

### Step 2: Webhook Module (webhooks.py)
Create `app/webhooks.py` with:
- Pydantic models: `SubscriptionIn`, `DeliveryOut`
- APIRouter with prefix="" (paths are full: /webhooks/...)
- Subscription endpoints (POST + GET)
- Delivery log endpoint (GET)
- `dispatch_webhook()` — async function that creates event and fires delivery
- `attempt_delivery()` — async function that POSTs to callback with retry logic
- `compute_signature()` — HMAC utility
- `retry_pending_deliveries()` — startup recovery

### Step 3: Integration (main.py)
- Import webhook router, include it in app
- Add `BackgroundTasks` dependency to `update_status`
- Add lifespan context manager for startup recovery
- Import `dispatch_webhook` from webhooks module

### Step 4: Tests (test_webhooks.py)
- Test subscription CRUD
- Test webhook dispatch on status update (mock httpx)
- Test retry behavior
- Test HMAC signature verification
- Verify existing tests still pass

## Key Implementation Details

### Signing (deterministic JSON)
```python
import hashlib, hmac, json

def compute_signature(payload: dict, secret: str) -> str:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={sig}"
```

### Exponential Backoff
```python
import asyncio

BACKOFF_SCHEDULE = [0, 10, 30, 90, 270]  # seconds for attempts 1-5

async def schedule_retry(delivery_id: int, attempt: int):
    if attempt >= 5:
        return  # mark failed
    delay = BACKOFF_SCHEDULE[attempt] if attempt < len(BACKOFF_SCHEDULE) else 270
    await asyncio.sleep(delay)
    await attempt_delivery(delivery_id)
```

### httpx Async Client
```python
import httpx

async def post_webhook(url: str, payload: dict, signature: str) -> tuple[int, str]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.post(
                url,
                json=payload,
                headers={"X-Tex-Signature": signature, "Content-Type": "application/json"},
            )
            return response.status_code, ""
        except httpx.RequestError as e:
            return 0, str(e)
```

## Version Pins

| Dependency | Version | Notes |
|---|---|---|
| Python | 3.12 | Existing |
| FastAPI | >=0.110 | Existing — BackgroundTasks available |
| SQLAlchemy | >=2.0 | Existing |
| httpx | >=0.27 | Existing in requirements.txt — used for async HTTP |
| uvicorn | >=0.29 | Existing |

No new dependencies needed — all requirements are already in `requirements.txt`.
