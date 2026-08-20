# Work Assignment — CR-2026-081

> **Team**: 4 developers working in parallel
> **Duration**: 2 days
> **Branch strategy**: Each dev works on their own branch, merge in order A → C → B → D

---

## Dev Assignment Overview

| Dev | Unit | Stories | Files Owned | Start Immediately? |
|---|---|---|---|---|
| **Dev A** | Webhooks (core) | US-001, US-002, US-003 | `app/db.py` (webhook tables), `app/webhooks.py`, `app/main.py` | ✅ Yes |
| **Dev B** | Webhooks (delivery log + tests) | US-004, backward compat | `tests/test_webhooks.py`, `app/webhooks.py` (delivery log only) | ⏳ เริ่มเต็มที่หลัง Dev A เสร็จ T3 |
| **Dev C** | COD Reconciliation | US-005, US-006, US-007 | `app/cod.py`, `app/db.py` (cod tables), `tests/test_cod.py` | ✅ Yes |
| **Dev D** | Finance Screen | US-008, US-009, US-010 | `app/finance.py`, `static/finance.html`, `static/finance.js`, `static/finance.css` | ⏳ UI ทำได้เลย, wire up รอ Dev C |

---

## Dev A — Webhooks Core

### Scope
สร้าง webhook system ทั้งหมด: registration, HMAC-signed dispatch, exponential backoff retry

### Tasks (ตามลำดับ)
1. **T1: Add webhook tables to db.py**
   - เพิ่ม `webhook_subscriptions` table (id, merchant_id UNIQUE, callback_url, secret, active, created_at, updated_at)
   - เพิ่ม `webhook_deliveries` table (id, event_id, merchant_id, parcel_id, status, payload, state, attempts, max_attempts, next_attempt_at, last_http_status, last_error, created_at, delivered_at, failed_at)
   - State values: `pending → attempting → delivered / retrying → failed`

2. **T2: Subscription endpoints**
   - สร้าง `app/webhooks.py` with FastAPI APIRouter
   - `POST /webhooks/subscriptions` — upsert (201 new, 200 update)
   - `GET /webhooks/subscriptions/{merchant_id}` — return subscription (ไม่ return secret)
   - Register router ใน `app/main.py`

3. **T3: Dispatch + signing + retry**
   - `compute_signature(payload, secret)` — HMAC-SHA256 → `sha256=<hex>`
   - JSON signing: `json.dumps(payload, separators=(",",":"), sort_keys=True)`
   - `dispatch_webhook(parcel_id, status, merchant_id)` — lookup subscription → create event → fire delivery
   - `attempt_delivery(delivery_id)` — POST with signature, handle success/failure, retry with backoff
   - Backoff schedule: 0s, 10s, 30s, 90s, 270s (5 attempts max)

4. **T4: Integration with update_status**
   - เพิ่ม `BackgroundTasks` parameter ใน `update_status` handler
   - เพิ่ม `background_tasks.add_task(dispatch_webhook, ...)` หลัง DB write
   - เพิ่ม FastAPI lifespan สำหรับ `retry_pending_deliveries()` on startup
   - **⚠️ Response shape ต้องไม่เปลี่ยน**: `{"id": ..., "status": ...}`

### Key Design Decisions
- HMAC: `sha256=<hex>` format (GitHub-style)
- Event ID: UUID4
- Payload: `{event_id, parcel_id, status, timestamp, merchant_id}` (minimal)
- HTTP client: httpx async (already in requirements.txt)
- Timeout: 10 seconds per attempt

### Reference Files
- Design: `.aidlc/specs/cr-2026-081/units/webhooks/design/`
- Test receiver: `webhook_receiver.py` (ใช้ทดสอบ manual)
- Merchants: `merchants.csv` (M-100, M-113, M-121 with secrets)

---

## Dev B — Webhooks Delivery Log + Tests

### Scope
Delivery log query endpoint + comprehensive integration tests + backward compatibility verification

### Tasks
5. **T5: Delivery log endpoint** (รอ Dev A เสร็จ T1-T3)
   - `GET /webhooks/deliveries?merchant_id={id}&parcel_id={id}` (parcel_id optional)
   - Return: event_id, parcel_id, merchant_id, status, state, attempts, last_http_status, created_at, delivered_at, failed_at

6. **T6: Integration tests**
   - สร้าง `tests/test_webhooks.py`
   - Test subscription CRUD (POST 201, POST 200 update, GET 200, GET 404)
   - Test dispatch on status update (mock httpx.AsyncClient)
   - Test HMAC signature (known input → known output)
   - Test retry (mock httpx returning 500 → verify state transitions)
   - Test delivery log query

7. **T7: Backward compatibility**
   - รัน `python -m pytest tests/test_parcels.py` — ต้อง pass ทั้ง 3 tests
   - Verify response shapes ไม่เปลี่ยน

### สิ่งที่ทำได้ระหว่างรอ Dev A
- เขียน test skeleton จาก design/api-spec.md
- เขียน test สำหรับ `compute_signature` (pure function)
- ศึกษา `webhook_receiver.py` เพื่อเข้าใจ HMAC format ที่ receiver expect
- เตรียม mock patterns สำหรับ httpx

### Reference Files
- API Spec: `.aidlc/specs/cr-2026-081/units/webhooks/design/api-spec.md`
- Components: `.aidlc/specs/cr-2026-081/units/webhooks/design/components.md`
- Existing tests: `starter-code/tests/test_parcels.py` (ห้ามแก้!)

---

## Dev C — COD Reconciliation

### Scope
Daily COD summary with 20:00 Bangkok cutoff, variance flagging, mark-settled

### Stories
- **US-005**: `GET /cod/summary?date=YYYY-MM-DD` — rider expected vs recorded
- **US-006**: Settlement day boundary (20:00 BKK cutoff)
- **US-007**: `POST /cod/settle` — mark rider's day as settled

### Tasks
1. **Add COD tables to db.py**
   - `cod_settlements` table (id, rider_id, date, settled_at, settled_by)
   - ⚠️ Unique constraint on (rider_id, date)

2. **Implement GET /cod/summary?date=**
   - สร้าง `app/cod.py` with APIRouter
   - Settlement day D = 20:00 BKK on D-1 (inclusive) → 20:00 BKK on D (exclusive)
   - 20:00 BKK = 13:00 UTC
   - Delivery at exactly 20:00:00 BKK → belongs to NEXT day
   - Query: parcels with status=DELIVERED ที่มี status_history.at อยู่ในช่วง settlement day
   - Per rider: count parcels, sum expected (cod_amount), sum recorded (cod_collections.amount), calculate variance
   - Flag if: `abs(variance) > 50 THB` OR `missing_collections > 0`
   - Return values in **whole THB** (existing data is Float THB in DB)
   - Register router ใน `app/main.py`

3. **Implement POST /cod/settle**
   - Accept: `{rider_id, date}`
   - Insert into cod_settlements (idempotent — if exists, return 200)
   - GET /cod/summary includes `settled` boolean per rider

4. **Tests**
   - สร้าง `tests/test_cod.py`
   - Seed test data แล้ว verify output matches `expected-cod-summary.csv`
   - Test both dates: 2026-09-15 (5 riders) and 2026-09-16 (3 riders — proves cutoff)
   - Test mark-settled + idempotency

### Critical: Settlement Day Boundary Logic
```
Settlement Day 2026-09-15:
  Start: 2026-09-14T20:00:00+07:00 = 2026-09-14T13:00:00Z (inclusive)
  End:   2026-09-15T20:00:00+07:00 = 2026-09-15T13:00:00Z (exclusive)

Settlement Day 2026-09-16:
  Start: 2026-09-15T20:00:00+07:00 = 2026-09-15T13:00:00Z (inclusive)
  End:   2026-09-16T20:00:00+07:00 = 2026-09-16T13:00:00Z (exclusive)
```

### Expected Output (ground truth)
See `expected-cod-summary.csv`:
```
2026-09-15: R-005(8,6090,0,NO), R-009(6,3254,0,NO), R-017(5,1829,-120,YES), R-023(4,2855,-1200,YES), R-031(5,3260,0,NO)
2026-09-16: R-017(1,199,0,NO), R-023(1,640,0,NO), R-031(1,875,0,NO)
```

### Reference Files
- Requirements: `.aidlc/specs/cr-2026-081/requirements.md` (US-005, US-006, US-007)
- Test data: `sample-cod-day.csv`, `expected-cod-summary.csv`
- Seeder: `starter-code/seed_cod.py` (run: `python seed_cod.py ../sample-cod-day.csv`)
- Existing schema: `starter-code/app/db.py` (parcels, status_history, cod_collections)

### ⚠️ Money Handling
- Existing DB stores money as **Float THB** (known debt — don't change)
- New `cod_settlements` table: no money columns needed
- API response: return whole THB integers (round existing floats)
- Internal calculation: treat as integers after rounding

---

## Dev D — Finance Reconciliation Screen

### Scope
Browser-based page for finance staff to view COD summary and mark riders as settled

### Stories
- **US-008**: Page with date picker + summary table
- **US-009**: Flagged riders highlighted visually
- **US-010**: Mark-settled button per rider

### Tasks
1. **Create static file structure**
   - `starter-code/static/finance.html` — main page
   - `starter-code/static/finance.js` — fetch + render logic
   - `starter-code/static/finance.css` — styling

2. **Implement finance route**
   - สร้าง `app/finance.py` — serves static files + page route
   - `GET /finance` → serves finance.html
   - Mount static files directory

3. **HTML + JS implementation**
   - Date picker (default: today)
   - On date change: fetch `GET /cod/summary?date=YYYY-MM-DD`
   - Render table: Rider, Parcels, Expected (THB), Recorded (THB), Variance (THB), Flagged, Settled, Action
   - Flagged rows: red/orange background or bold — ต้อง stand out ไม่ต้องหา
   - Settle button per row: POST `/cod/settle` → update row visually

4. **Register router in main.py**
   - `app.include_router(finance_router)`

### Design Constraints
- ❌ No CDN — ห้ามดึง framework/font/icon จาก internet
- ❌ No build step — plain HTML + vanilla JS + CSS
- ✅ Served by FastAPI — StaticFiles mount
- ✅ ทำงานได้ offline (demo venue อาจไม่มี Wi-Fi)

### สิ่งที่ทำได้ระหว่างรอ Dev C
- ออกแบบ HTML layout + CSS styling ได้เลย
- ใช้ mock JSON data ทดสอบ rendering:
  ```json
  [
    {"rider_id":"R-005","parcels":8,"expected_thb":6090,"recorded_thb":6090,"variance_thb":0,"missing_collections":0,"flagged":false,"settled":false},
    {"rider_id":"R-017","parcels":5,"expected_thb":1829,"recorded_thb":1709,"variance_thb":-120,"missing_collections":0,"flagged":true,"settled":false}
  ]
  ```
- เขียน settle button logic (เปลี่ยน endpoint ทีหลัง)
- ทำ responsive layout, print-friendly styles (finance พิมพ์ออกมาด้วย)

### Reference Files
- Requirements: `.aidlc/specs/cr-2026-081/requirements.md` (US-008, US-009, US-010)
- Expected data: `expected-cod-summary.csv`

---

## File Conflict Prevention

| File | Dev A | Dev B | Dev C | Dev D |
|---|---|---|---|---|
| `app/db.py` | ✏️ webhook tables | — | ✏️ cod tables | — |
| `app/main.py` | ✏️ webhook router + lifespan | — | ✏️ cod router | ✏️ finance router |
| `app/webhooks.py` | ✏️ create + core logic | ✏️ delivery log endpoint | — | — |
| `app/cod.py` | — | — | ✏️ create | — |
| `app/finance.py` | — | — | — | ✏️ create |
| `static/*` | — | — | — | ✏️ create |
| `tests/test_webhooks.py` | — | ✏️ create | — | — |
| `tests/test_cod.py` | — | — | ✏️ create | — |
| `tests/test_parcels.py` | — | 👁️ verify only | — | — |

**Rule**: `app/db.py` และ `app/main.py` จะมีหลายคนแก้ — ให้ Dev A merge ก่อน แล้วคนอื่น rebase ตาม

---

## Merge Order

```
1. Dev A merges first (webhook tables + core + main.py edits)
2. Dev C merges (COD tables + cod.py + main.py: include cod_router)
3. Dev B merges (delivery log + tests)
4. Dev D merges last (finance.py + static/ + main.py: include finance_router)
```

---

## Definition of Done (per dev)

### Dev A ✅ when:
- [x] `POST /webhooks/subscriptions` works (register M-100 from merchants.csv)
- [x] Status update → webhook_receiver.py shows signed event within 30s
- [x] `sig OK` in receiver output
- [x] Stop receiver → update status → 5 retries in delivery table

### Dev B ✅ when:
- [ ] `GET /webhooks/deliveries?merchant_id=M-100` returns delivery history
- [ ] All tests in `test_webhooks.py` pass
- [ ] All 3 original tests in `test_parcels.py` still pass (unmodified)

### Dev C ✅ when:
- [x] `GET /cod/summary?date=2026-09-15` matches expected-cod-summary.csv exactly
- [x] `GET /cod/summary?date=2026-09-16` returns exactly 3 rows (proves cutoff)
- [x] `POST /cod/settle` marks rider as settled (idempotent)
- [ ] All tests in `test_cod.py` pass

### Dev D ✅ when:
- [x] `GET /finance` serves a working page in browser
- [x] Pick date → table renders correctly
- [x] Flagged riders stand out visually (no hunting)
- [x] Settle button works → row updates without page reload
- [x] Works offline (no external network requests)

---

## Quick Start (ทุกคน)

```bash
cd starter-code
pip install -r requirements.txt
python -m pytest                           # 3 tests pass — baseline
python seed_cod.py ../sample-cod-day.csv   # seed test data
uvicorn app.main:app --reload              # start server on :8000
```

## Quick Test (after implementation)

```bash
# Dev A test:
python ../webhook_receiver.py              # terminal 2
# Then: POST a subscription, PUT a status → see signed event

# Dev C test:
curl http://localhost:8000/cod/summary?date=2026-09-15
# Compare with expected-cod-summary.csv

# Dev D test:
# Open http://localhost:8000/finance in browser
```
