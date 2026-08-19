# API Specification — Webhooks

## New Endpoints

### POST /webhooks/subscriptions

**Purpose**: Register or update a webhook subscription for a merchant.

**Request Body**:
```json
{
  "merchant_id": "M-100",
  "callback_url": "http://localhost:9410/webhooks/parceltrack",
  "secret": "whsec_m100_7d3f9a"
}
```

**Response 201** (created):
```json
{
  "merchant_id": "M-100",
  "callback_url": "http://localhost:9410/webhooks/parceltrack",
  "active": true,
  "created_at": "2026-09-15T02:00:00Z"
}
```

**Response 200** (updated existing):
```json
{
  "merchant_id": "M-100",
  "callback_url": "http://localhost:9410/webhooks/parceltrack",
  "active": true,
  "updated_at": "2026-09-15T03:00:00Z"
}
```

**Notes**: Secret is NOT returned in responses. Upsert behavior on merchant_id.

---

### GET /webhooks/subscriptions/{merchant_id}

**Purpose**: Retrieve subscription details (excluding secret).

**Response 200**:
```json
{
  "merchant_id": "M-100",
  "callback_url": "http://localhost:9410/webhooks/parceltrack",
  "active": true,
  "created_at": "2026-09-15T02:00:00Z",
  "updated_at": "2026-09-15T02:00:00Z"
}
```

**Response 404**: `{"detail": "subscription not found"}`

---

### GET /webhooks/deliveries

**Purpose**: Query the delivery log.

**Query Parameters**:
- `merchant_id` (required): Filter by merchant
- `parcel_id` (optional): Filter by parcel

**Response 200**:
```json
[
  {
    "event_id": "a1b2c3d4-...",
    "parcel_id": "TEX-2026-000001",
    "merchant_id": "M-100",
    "status": "DELIVERED",
    "state": "delivered",
    "attempts": 1,
    "last_http_status": 200,
    "created_at": "2026-09-15T02:12:30Z",
    "delivered_at": "2026-09-15T02:12:31Z"
  }
]
```

---

## Webhook Event Payload (sent to merchant callback)

**POST to `{callback_url}`**

**Headers**:
- `Content-Type: application/json`
- `X-Tex-Signature: sha256=<hex_hmac>`

**Body**:
```json
{
  "event_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "parcel_id": "TEX-2026-000001",
  "status": "DELIVERED",
  "timestamp": "2026-09-15T02:12:00Z",
  "merchant_id": "M-100"
}
```

**Signature Computation**:
```python
import hashlib, hmac, json

body_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
signature = hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()
header_value = f"sha256={signature}"
```

**Note**: Use compact JSON with sorted keys for deterministic signing.

---

## Existing Endpoints (UNCHANGED)

- `PUT /parcels/{parcel_id}/status` — behavior unchanged; webhook dispatch added as a **side effect** via BackgroundTask (does not alter response shape or timing).
