# Design — Webhooks Unit

## Summary
Webhook subsystem for ParcelTrack: merchant registration, HMAC-signed event dispatch on status changes, exponential backoff retry (max 5), and delivery log query. Implemented as a new Python module (`app/webhooks.py`) with new SQLite tables, integrated inline into the existing `update_status` handler via FastAPI BackgroundTasks.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                       FastAPI Application                         │
├─────────────────────────────────────────────────────────────────┤
│  Existing: app/main.py                                           │
│    PUT /parcels/{id}/status ──┐                                  │
│                               │ fires BackgroundTask             │
│  New: app/webhooks.py         ▼                                  │
│    POST /webhooks/subscriptions  (register)                      │
│    GET  /webhooks/subscriptions/{merchant_id}                    │
│    GET  /webhooks/deliveries     (query log)                     │
│    dispatch_webhook(parcel_id, status, merchant_id)              │
│    retry_pending_deliveries() ← called on startup                │
├─────────────────────────────────────────────────────────────────┤
│  app/db.py (extended)                                            │
│    + webhook_subscriptions table                                 │
│    + webhook_deliveries table                                    │
└─────────────────────────────────────────────────────────────────┘
         │                              │
         ▼                              ▼
   ┌───────────┐                ┌──────────────────┐
   │  SQLite   │                │ Merchant Endpoint │
   │ (tables)  │                │ (HTTP callback)   │
   └───────────┘                └──────────────────┘
```

## Traceability

| Story | Components | Endpoints | Tables |
|---|---|---|---|
| US-001 | WebhookRouter, SubscriptionStore | POST /webhooks/subscriptions, GET /webhooks/subscriptions/{id} | webhook_subscriptions |
| US-002 | WebhookDispatcher, SigningService | (triggered by PUT /parcels/{id}/status) | webhook_deliveries |
| US-003 | RetryScheduler | (background) | webhook_deliveries |
| US-004 | DeliveryLogRouter | GET /webhooks/deliveries | webhook_deliveries |

## Design Files

| File | Content |
|---|---|
| `design/data-model.md` | Table schemas for webhook_subscriptions and webhook_deliveries |
| `design/api-spec.md` | New endpoint specifications |
| `design/components.md` | Module structure and component responsibilities |
| `design/integration.md` | How webhooks integrate with existing status update |
| `design/implementation.md` | File-by-file implementation plan |
