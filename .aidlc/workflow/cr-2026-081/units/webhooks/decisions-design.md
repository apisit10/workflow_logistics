# Design Decisions — Unit: Webhooks

## Context Summary
- **Unit**: Webhooks (US-001, US-002, US-003, US-004)
- **Stack**: Python 3.12 / FastAPI / SQLAlchemy Core / SQLite (brownfield — keep existing patterns)
- **Scope**: Webhook registration, HMAC-signed dispatch, exponential backoff retry, delivery log
- **Constraint**: No message broker; in-process background tasks with retry table. Must not alter existing endpoints.
- **Integration**: Hooks into existing `PUT /parcels/{id}/status` to trigger dispatch

---

## Decision Questions

### D3-1: Background Task Strategy
**Question**: How should webhook delivery (and retries) run in the background without a message broker?
- 1) asyncio background tasks (FastAPI BackgroundTasks) — simple, in-process, lost on restart **(Recommended)**
- 2) APScheduler — persistent job scheduling with SQLite backend
- 3) Threading — manual thread pool for delivery workers
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-2: Retry Persistence
**Question**: How should pending retries survive a server restart?
- 1) Retry table in SQLite — on startup, re-queue any pending deliveries from the table **(Recommended)**
- 2) No persistence — accept that in-flight retries are lost on restart (document as limitation)
- 3) File-based queue — write pending deliveries to a JSON file
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-3: Webhook Dispatch Trigger
**Question**: How should the webhook dispatch be triggered when a status update occurs?
- 1) Inline in the existing `update_status` handler — after the DB write, fire the background task **(Recommended)**
- 2) Database polling — a periodic task checks for new status_history rows
- 3) SQLAlchemy event listener — hook into after_insert on status_history
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-4: HMAC Signature Format
**Question**: What format for the `X-Tex-Signature` header value?
- 1) `sha256=<hex>` — standard format (GitHub-style), test receiver accepts this **(Recommended)**
- 2) Bare hex — just the HMAC hex digest
- 3) Both — send `sha256=<hex>` (receiver accepts both formats)
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-5: Event ID Generation
**Question**: How should webhook event IDs be generated?
- 1) UUID4 — random, unique, no ordering guarantee **(Recommended)**
- 2) ULID — sortable, time-ordered, unique
- 3) Sequential integer — simple but reveals volume
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-6: Delivery State Machine
**Question**: What states should a webhook delivery track?
- 1) Simple: pending → delivered / failed **(Recommended)**
- 2) Detailed: pending → attempting → delivered / retrying → failed
- 3) Minimal: just success/failure count
- 4) Other (please specify): _______

**Answer**: 2

---

### D3-7: Correctness & Testing
**Question**: What testing approach for webhook functionality?
- 1) Integration tests with httpx TestClient + mock HTTP server for delivery verification **(Recommended)**
- 2) Unit tests only — mock everything, test logic in isolation
- 3) Full end-to-end with actual webhook_receiver.py subprocess
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-8: Observability Strategy
**Question**: What level of observability does this service need?
- 1) Minimal — structured logging + health endpoint (sufficient for internal tool at current scale) **(Recommended)**
- 2) Standard — logging + metrics + health + readiness
- 3) Full — logging + metrics + distributed tracing + alerting + dashboards
- 4) None — skip observability entirely
- 5) Other (please specify): _______

**Answer**: 1

---

### D3-9: Error Tracking
**Question**: How should runtime errors be captured and reported?
- 1) Log-based only — errors in structured logs **(Recommended for current scale)**
- 2) Dedicated error tracking service (Sentry / Datadog)
- 3) None — no error tracking beyond print statements
- 4) Other (please specify): _______

**Answer**: 1

---

### D3-10: Health & Lifecycle
**Question**: What lifecycle management does the service need?
- 1) Basic health endpoint only (sufficient for local/simple deployment) **(Recommended)**
- 2) Health + readiness + graceful shutdown
- 3) Health + readiness + graceful shutdown + startup probe
- 4) Other (please specify): _______

**Answer**: 1

---

## Decisions Summary
<!-- Machine-readable compact summary. Downstream phases: read ONLY this section. -->
- D3-1 Background Tasks: asyncio (FastAPI BackgroundTasks) — in-process, lost on restart
- D3-2 Retry Persistence: SQLite retry table — re-queue pending on startup
- D3-3 Dispatch Trigger: Inline in update_status handler — fire background task after DB write
- D3-4 HMAC Format: sha256=<hex> (GitHub-style)
- D3-5 Event ID: UUID4
- D3-6 Delivery States: Detailed — pending → attempting → delivered / retrying → failed
- D3-7 Testing: Integration tests with httpx TestClient + mock HTTP server
- D3-8 Observability: Minimal — structured logging + health endpoint
- D3-9 Error Tracking: Log-based only
- D3-10 Lifecycle: Basic health endpoint only

## Validation Notes
- ✅ No conflicts. All choices are coherent for a solo-dev brownfield extension with no cloud deployment.
