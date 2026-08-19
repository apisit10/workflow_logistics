# Integration — Webhooks

## Integration with Existing Code

### Hook Point: update_status handler (app/main.py)

The existing `update_status` handler is the single point where webhooks are triggered. The modification is minimal and additive:

**Before** (existing):
```python
@app.put("/parcels/{parcel_id}/status")
def update_status(parcel_id: str, body: StatusIn):
    with engine.begin() as conn:
        # ... existing logic ...
        conn.execute(parcels.update().where(...).values(**values))
        conn.execute(status_history.insert().values(...))
    return {"id": parcel_id, "status": body.status}
```

**After** (with webhook integration):
```python
@app.put("/parcels/{parcel_id}/status")
def update_status(parcel_id: str, body: StatusIn, background_tasks: BackgroundTasks):
    with engine.begin() as conn:
        row = conn.execute(sa.select(parcels).where(parcels.c.id == parcel_id)).mappings().first()
        if not row:
            raise HTTPException(404, "parcel not found")
        values = {"status": body.status, "updated_at": now()}
        if body.rider_id:
            values["rider_id"] = body.rider_id
        conn.execute(parcels.update().where(parcels.c.id == parcel_id).values(**values))
        conn.execute(status_history.insert().values(parcel_id=parcel_id, status=body.status, note=body.note, at=now()))
    # NEW: fire webhook dispatch as background task
    background_tasks.add_task(dispatch_webhook, parcel_id, body.status, row["merchant_id"])
    return {"id": parcel_id, "status": body.status}
```

**Key guarantees**:
- Response shape unchanged: `{"id": ..., "status": ...}`
- Response timing unchanged: background task runs AFTER response is sent
- If no webhook subscription exists for the merchant, `dispatch_webhook` is a no-op
- BackgroundTasks parameter is injected by FastAPI — no caller changes needed

### Startup Integration

```python
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: re-queue pending webhook deliveries
    retry_pending_deliveries()
    yield
    # Shutdown: nothing to clean up (in-flight tasks will be lost — documented limitation)

app = FastAPI(title="ParcelTrack", version="1.4.2", lifespan=lifespan)
```

### Router Registration

```python
from app.webhooks import router as webhook_router
app.include_router(webhook_router)
```

## External Integration: Merchant Callbacks

### Request Flow
```
status update → DB write → response sent → background task starts
  → look up subscription → build payload → sign with HMAC → POST to callback_url
  → if 2xx: mark delivered
  → if fail: schedule retry (exponential backoff)
```

### Timeout & Error Handling
- HTTP timeout: 10 seconds per attempt
- Connection errors: treated as failures, retry scheduled
- 4xx responses: treated as permanent failure (except 429 Too Many Requests → retry)
- 5xx responses: transient failure → retry
- Merchant returning 401: signature mismatch — still retry (merchant may fix their verification)

### Documented Limitations (Phase-2 upgrade path)
- No message broker: deliveries lost if server crashes mid-retry-wait
- Retry state persists in SQLite: on restart, pending deliveries are re-queued
- No dead letter queue: after 5 failed attempts, the event is marked failed permanently
- No webhook subscription webhooks (no notification that a subscription was created/deleted)
- Recommended Phase-2: Replace in-process tasks with a proper queue (Redis/RabbitMQ) for durability
