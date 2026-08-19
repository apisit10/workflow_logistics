# Data Model — Webhooks

## New Tables

### webhook_subscriptions

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | Integer | PK, autoincrement | Internal row ID |
| merchant_id | String | UNIQUE, NOT NULL | Merchant identifier (e.g., M-100) |
| callback_url | String | NOT NULL | HTTP(S) URL to POST events to |
| secret | String | NOT NULL | HMAC-SHA256 signing secret |
| active | Boolean | NOT NULL, default True | Whether subscription is active |
| created_at | String | NOT NULL | ISO UTC timestamp + "Z" |
| updated_at | String | NOT NULL | ISO UTC timestamp + "Z" |

**Notes**:
- One subscription per merchant_id (UNIQUE constraint — upsert on re-register)
- Secret stored as plaintext (acceptable for internal service; no external user access)
- Timestamps follow existing convention: naive UTC ISO string + "Z"

### webhook_deliveries

| Column | Type | Constraints | Description |
|---|---|---|---|
| id | Integer | PK, autoincrement | Internal row ID |
| event_id | String | NOT NULL, INDEX | UUID4 — unique per event |
| merchant_id | String | NOT NULL, INDEX | Which merchant this delivery is for |
| parcel_id | String | NOT NULL, INDEX | Which parcel triggered the event |
| status | String | NOT NULL | The parcel status that triggered the event |
| payload | String | NOT NULL | JSON string of the event body sent |
| state | String | NOT NULL, default "pending" | pending / attempting / delivered / retrying / failed |
| attempts | Integer | NOT NULL, default 0 | Number of delivery attempts made |
| max_attempts | Integer | NOT NULL, default 5 | Maximum retry attempts |
| next_attempt_at | String | NULL | ISO UTC timestamp for next retry (NULL if delivered/failed) |
| last_http_status | Integer | NULL | HTTP status code from last attempt |
| last_error | String | NULL | Error message from last attempt (connection error, timeout, etc.) |
| created_at | String | NOT NULL | When the event was created |
| delivered_at | String | NULL | When successfully delivered |
| failed_at | String | NULL | When permanently failed (after all retries) |

**Notes**:
- `state` values: `pending` (initial, awaiting first attempt), `attempting` (delivery in progress), `delivered` (2xx received), `retrying` (failed attempt, awaiting next retry), `failed` (max attempts exhausted)
- `next_attempt_at` is used by the startup recovery: SELECT WHERE state IN ('pending','retrying') AND next_attempt_at IS NOT NULL
- Indexes on merchant_id, parcel_id, event_id for query performance

## Existing Tables (read-only by this unit)

- `parcels` — read `merchant_id` to find subscription
- `status_history` — not directly read (webhook triggered inline, not by polling)

## Migration Strategy

Additive only — `metadata.create_all(engine)` in `init_db()` will create the new tables alongside existing ones. No ALTER TABLE needed.
