# Tasks Decisions — Unit: Webhooks

## Context Summary
- **Unit**: Webhooks (US-001, US-002, US-003, US-004)
- **Components**: 5 (WebhookRouter, dispatch_webhook, attempt_delivery, retry_pending_deliveries, compute_signature)
- **Tables**: 2 new (webhook_subscriptions, webhook_deliveries)
- **Endpoints**: 3 new + 1 modified (update_status integration)
- **Integrations**: 1 external (merchant HTTP callbacks)
- **State machine**: 5 states (pending → attempting → delivered / retrying → failed)
- **Stack**: Python/FastAPI/SQLAlchemy Core/SQLite, httpx for async delivery

---

## Decision Questions

### D4-1: Task Breakdown Strategy
**Question**: How should the webhook implementation be broken into tasks?
- 1) By component — one task per component (data model, router, dispatcher, retry, integration) **(Recommended)**
- 2) By story — one task per user story
- 3) By layer — data layer first, then API layer, then business logic
- 4) Other (please specify): _______

**Answer**: 1

---

### D4-2: Implementation Approach
**Question**: Should tests be written before or after the implementation code?
- 1) Test-after — implement first, add tests once it works **(Recommended for brownfield extension)**
- 2) TDD — write failing tests first, then implement to pass
- 3) Mixed — TDD for core logic (signing, retry), test-after for CRUD
- 4) Other (please specify): _______

**Answer**: 1

---

### D4-3: Component Priority
**Question**: In what order should components be built?
- 1) Data model → Subscriptions API → Dispatch + Signing → Retry → Integration → Tests **(Recommended)**
- 2) End-to-end thin slice: minimal dispatch first, then enrichment
- 3) Outside-in: tests first defining expected behavior, then fill in
- 4) Other (please specify): _______

**Answer**: 1

---

### D4-4: External Integration During Dev
**Question**: How should merchant callback endpoints be handled during development?
- 1) Use the provided webhook_receiver.py for manual verification; mock httpx in tests **(Recommended)**
- 2) Write a mock server into the test suite
- 3) Only test with the real webhook_receiver.py (no mocking)
- 4) Other (please specify): _______

**Answer**: 1

---

### D4-5: Task Granularity
**Question**: What scope should each task cover?
- 1) Single-concern — each task does one thing (e.g., "add tables", "add subscription endpoint", "add signing") **(Recommended)**
- 2) Multi-concern — larger tasks combining related pieces (e.g., "subscription CRUD + tests")
- 3) Atomic — very small tasks (e.g., "add table definition", "add INSERT query", "add endpoint handler" separately)
- 4) Other (please specify): _______

**Answer**: 1

---

### D4-6: Execution Mode
**Question**: Should tasks be executed sequentially or in parallel waves?
- 1) Sequential — one task at a time, simpler for solo dev **(Recommended)**
- 2) Waves — group independent tasks for parallel execution
- 3) Other (please specify): _______

**Answer**: 1

---

## Decisions Summary
<!-- Machine-readable compact summary. Downstream phases: read ONLY this section. -->
- D4-1 Breakdown: By component — one task per component
- D4-2 Approach: Test-after — implement first, add tests once working
- D4-3 Priority: Data model → Subscriptions API → Dispatch + Signing → Retry → Integration → Tests
- D4-4 Integration: Use webhook_receiver.py for manual verification; mock httpx in tests
- D4-5 Granularity: Single-concern — each task does one thing
- D4-6 Execution: Sequential — one task at a time

## Validation Notes
- ✅ No conflicts. Test-after with integration tests matches D3-7. Sequential execution suits medium team working on same unit.
