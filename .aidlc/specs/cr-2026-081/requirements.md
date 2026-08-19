# Requirements — CR-2026-081

## Summary
- **Total Stories**: 10 across 3 functional areas
- **Priority**: 6 High, 3 Medium, 1 Low
- **User Types**: Merchants (systems), Finance staff, Riders (existing — no new stories)
- **Key Entities**: Webhook subscription, webhook delivery, COD settlement, settlement day
- **Integrations**: Merchant callback URLs (3), timezone conversion (Asia/Bangkok ↔ UTC)
- **Core Flows**:
  - Merchant registers webhook → status change fires signed event → retry on failure
  - Finance queries COD summary by date → sees rider variances → marks settled
  - Finance opens screen → picks date → reviews riders → marks settled visually

---

## Functional Area 1: Merchant Status Webhooks

### US-001: Webhook Registration
**As a** merchant system  
**I want** to register a callback URL and secret for parcel status notifications  
**So that** I receive push events instead of polling the status endpoint  

**Priority**: High  
**Source**: D1-2, change-request.md §1  

**Acceptance Criteria**:
1. WHEN a merchant sends a POST to `/webhooks/subscriptions` with `merchant_id`, `callback_url`, and `secret`, THEN the system stores the subscription and returns 201 with the subscription details.
2. IF a subscription already exists for the given `merchant_id`, THEN the system updates the existing subscription (callback_url, secret) and returns 200.
3. WHEN a GET request is sent to `/webhooks/subscriptions/{merchant_id}`, THEN the system returns the subscription details (excluding the secret).

**Dependencies**: None

---

### US-002: Webhook Event Dispatch
**As a** merchant system  
**I want** to receive a signed HTTP POST within 30 seconds of any parcel status change  
**So that** I can update my order tracking without polling  

**Priority**: High  
**Source**: D1-2, change-request.md §1, vision-document.md §Features  

**Acceptance Criteria**:
1. WHEN a parcel's status is updated via `PUT /parcels/{id}/status`, THEN the system dispatches a webhook event to all merchants subscribed for that parcel's `merchant_id` within 30 seconds.
2. The system shall include in the event payload: `event_id` (UUID), `parcel_id`, `status`, `timestamp`, and `merchant_id`.
3. The system shall sign the raw JSON body using HMAC-SHA256 with the merchant's secret and include the signature in the `X-Tex-Signature` header as `sha256=<hex>`.
4. IF the merchant endpoint returns HTTP 2xx, THEN the delivery is marked as `delivered` in the delivery log.

**Dependencies**: US-001

---

### US-003: Webhook Retry with Backoff
**As a** merchant system  
**I want** failed webhook deliveries to be retried with exponential backoff  
**So that** temporary outages on my side don't cause me to miss events  

**Priority**: High  
**Source**: D1-5, change-request.md §1  

**Acceptance Criteria**:
1. IF the merchant endpoint returns a non-2xx status or the connection fails, THEN the system retries delivery up to 5 times with exponential backoff (approximately 10s, 30s, 90s, 270s, 810s).
2. WHEN all 5 retry attempts fail, THEN the delivery is marked as `failed` in the delivery log and no further attempts are made for that event.
3. WHILE a delivery is pending retry, IF a new status change occurs for the same parcel, THEN the new event is queued independently (no deduplication across events).

**Dependencies**: US-002

---

### US-004: Webhook Delivery Log
**As a** merchant system  
**I want** to query the delivery log for my webhook events  
**So that** I can verify which events were delivered and diagnose failures  

**Priority**: Medium  
**Source**: change-request.md §1 ("We need to see a log of what was delivered")  

**Acceptance Criteria**:
1. WHEN a GET request is sent to `/webhooks/deliveries?merchant_id={id}`, THEN the system returns a list of delivery attempts with: event_id, parcel_id, status, attempt_number, http_status, delivered_at or failed_at.
2. The system shall retain delivery log entries for at least 7 days.
3. WHEN filtering by `parcel_id` query parameter, THEN only deliveries for that parcel are returned.

**Dependencies**: US-002

---

## Functional Area 2: COD Reconciliation

### US-005: Daily COD Summary Endpoint
**As a** finance staff member  
**I want** to query `GET /cod/summary?date=YYYY-MM-DD` and get each rider's expected vs recorded collections  
**So that** I can see same-day variance and flag problems by 20:30  

**Priority**: High  
**Source**: D1-3, change-request.md §2, expected-cod-summary.csv  

**Acceptance Criteria**:
1. WHEN a GET request is sent to `/cod/summary?date=2026-09-15`, THEN the system returns a JSON array with one entry per rider who had DELIVERED parcels in settlement day 2026-09-15 (20:00 BKK on Sep 14 inclusive → 20:00 BKK on Sep 15 exclusive).
2. Each entry shall contain: `rider_id`, `parcels` (count), `expected_thb` (integer), `recorded_thb` (integer), `variance_thb` (integer), `missing_collections` (count), `flagged` (boolean).
3. The system shall flag a rider IF `abs(variance_thb) > 50` OR `missing_collections > 0`.
4. WHEN `GET /cod/summary?date=2026-09-16` is called with the seeded data, THEN exactly 3 rows are returned (R-017: 199, R-023: 640, R-031: 875 — all clean), proving the 20:00 Bangkok cutoff is implemented rather than a UTC calendar day.

**Dependencies**: None (reads existing tables)

---

### US-006: COD Settlement Day Boundary
**As a** finance staff member  
**I want** the system to use a 20:00 Asia/Bangkok cutoff for settlement days  
**So that** the daily report matches how we actually close the books  

**Priority**: High  
**Source**: change-request.md §"The settlement day", vision-document.md §Business Constraints  

**Acceptance Criteria**:
1. The system shall define settlement day D as: deliveries with `status_history.at` timestamps from 13:00:00Z on D-1 (inclusive) to 13:00:00Z on D (exclusive) — which equals 20:00 BKK on D-1 to 20:00 BKK on D.
2. IF a delivery occurs at exactly 20:00:00 Bangkok (13:00:00Z), THEN it belongs to the NEXT settlement day.
3. The system shall convert stored UTC timestamps to Asia/Bangkok for cutoff comparison, not the other way around.

**Dependencies**: US-005

---

### US-007: Mark Rider Settlement
**As a** finance staff member  
**I want** to mark a rider's day as "settled" after counting their cash  
**So that** I have a record of which riders have been reconciled  

**Priority**: Medium  
**Source**: change-request.md §2, vision-document.md §Features  

**Acceptance Criteria**:
1. WHEN a POST request is sent to `/cod/settle` with `rider_id` and `date`, THEN the system records that rider's settlement day as settled and returns 200.
2. IF the rider has already been settled for that date, THEN the system returns 200 idempotently (no error).
3. WHEN `GET /cod/summary?date=` is called, THEN each rider entry includes a `settled` boolean field.

**Dependencies**: US-005

---

## Functional Area 3: Finance Reconciliation Screen

### US-008: Finance Screen — Date Picker and Summary View
**As a** finance staff member  
**I want** to open a web page, pick a date, and see every rider's expected vs recorded COD  
**So that** I can close the day without paper sheets  

**Priority**: High  
**Source**: D1-6, change-request.md §3, vision-document.md §Features  

**Acceptance Criteria**:
1. WHEN a finance user opens the screen at `/finance`, THEN a page loads with a date picker defaulting to today's date.
2. WHEN the user selects a date, THEN the page fetches `/cod/summary?date=` and displays a table with columns: Rider, Parcels, Expected (THB), Recorded (THB), Variance (THB), Flagged, Settled.
3. The system shall serve the page as static HTML + JS from the FastAPI application with no external runtime dependencies (no CDN, no external fonts/icons).

**Dependencies**: US-005, US-007

---

### US-009: Finance Screen — Problem Highlighting
**As a** finance staff member  
**I want** flagged riders to stand out visually without me hunting for them  
**So that** I immediately see who has a problem  

**Priority**: Medium  
**Source**: change-request.md §3 ("have the problems stand out")  

**Acceptance Criteria**:
1. WHILE the summary table is displayed, IF a rider's row has `flagged=true`, THEN that row shall be visually distinct (e.g., highlighted background, bold text, or warning icon) without requiring user action.
2. The system shall sort flagged riders above non-flagged riders OR provide a clear visual separation.

**Dependencies**: US-008

---

### US-010: Finance Screen — Mark Settled
**As a** finance staff member  
**I want** to click a button to mark a rider's day as settled from the screen  
**So that** I can tick off riders as I count their cash  

**Priority**: Low  
**Source**: change-request.md §3 ("tick a rider off once the cash is counted")  

**Acceptance Criteria**:
1. WHEN the user clicks the "settle" action for a rider row, THEN the page calls `POST /cod/settle` with the rider_id and date.
2. IF the API returns 200, THEN the row updates to show the rider as settled (visual change, no page reload required).
3. IF the API returns an error, THEN the page displays an error message near the affected row.

**Dependencies**: US-007, US-008

---

## Story Summary

| ID | Title | Area | Priority | Dependencies |
|---|---|---|---|---|
| US-001 | Webhook Registration | Webhooks | High | — |
| US-002 | Webhook Event Dispatch | Webhooks | High | US-001 |
| US-003 | Webhook Retry with Backoff | Webhooks | High | US-002 |
| US-004 | Webhook Delivery Log | Webhooks | Medium | US-002 |
| US-005 | Daily COD Summary Endpoint | COD | High | — |
| US-006 | COD Settlement Day Boundary | COD | High | US-005 |
| US-007 | Mark Rider Settlement | COD | Medium | US-005 |
| US-008 | Finance Screen — Date & Summary | Screen | High | US-005, US-007 |
| US-009 | Finance Screen — Problem Highlighting | Screen | Medium | US-008 |
| US-010 | Finance Screen — Mark Settled | Screen | Low | US-007, US-008 |

## Non-Functional Notes
- **Backward compatibility**: All existing endpoints and response shapes must remain unchanged. Existing 3 tests must pass unmodified.
- **Money representation**: New money fields stored as integer satang internally. API responses in whole THB for human readability (divide by 100).
- **Webhook timing**: First delivery attempt within 30 seconds of status change.
- **Idempotency**: Merchants should tolerate duplicate webhook deliveries (documented guidance; event_id enables dedup).
- **Timezone**: All cutoff logic uses Asia/Bangkok (UTC+7). Stored timestamps remain naive UTC + "Z" format.

## External References

| Source | Stories Derived | What Was Used |
|---|---|---|
| change-request.md | US-001–US-010 | Verbatim requirements §1–§3, acceptance snapshot, settlement day definition |
| vision-document.md | US-002, US-005–US-007 | Business constraints, success metrics, feature scope |
| expected-cod-summary.csv | US-005, US-006 | Ground truth data for validation |
| technical-environment.md | US-008 | Screen constraints (no CDN, served by API) |
| merchants.csv | US-001 | Merchant callback URLs and secrets |
