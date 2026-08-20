# Audit Trail — cr-2026-081 / Unit: webhooks

### [2026-08-20T04:00:00Z] Implement (Webhooks): Task T6 complete
- **Phase**: Implement
- **Action**: Task-complete — integration tests for webhook functionality (T6)
- **Artifacts**: tests/test_webhooks.py (new, 18 test cases), tests/conftest.py (new)
- **Tests**: `python -m pytest -v` → 21 passed, 0 failed, 0 errors (18 webhooks + 3 existing parcels)
- **Coverage**: compute_signature (format/known-vector/receiver-compat), subscription CRUD (201 create / 200 update / GET 200 / 404) with secret never returned, dispatch-on-status-update, retry-to-failed after 5 attempts, single-attempt state transitions (delivered/retrying/connection-error), delivery-log query (filter/empty/422/field-shape), and update_status response-shape backward-compat guard (T7)
- **Notes**: Added `tests/conftest.py` session-scoped autouse fixture that wipes webhook tables before the session. Rationale: the persistent SQLite DB plus dispatch-in-update_status via BackgroundTask means a stale active subscription would make the existing test_parcels.py status update fire a real webhook and retry with the real backoff (10/30/90/270s), which manifests as the suite hanging. The fixture guarantees a clean webhook state so the existing tests never trigger a real network call.
- **Outcome**: All 7 webhooks tasks (T1–T7) now complete. Webhooks unit implementation done; tests green.
