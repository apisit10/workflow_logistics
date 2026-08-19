# Requirements Decisions

## Context Summary
- **Project**: ParcelTrack COD & Notification Upgrade (Thunder Express)
- **Type**: Brownfield — extending existing FastAPI/SQLite service
- **Feature**: Add merchant status webhooks, daily COD reconciliation (20:00 BKK cutoff), finance reconciliation screen
- **Constraints**: No breaking changes to existing API; additive-only DB; integer satang for new money fields; no message broker; screen served by API (no CDN)
- **Stack**: Python 3.12 / FastAPI / SQLAlchemy Core / SQLite
- **Users**: Merchants (systems), Finance staff (5), Riders (existing, no changes)

---

## Decision Questions

### D1-1: Feature Scope & Priority
**Question**: The change request has 3 feature areas. What is the delivery priority?
- 1) All 3 features are equally critical — deliver together
- 2) Webhooks first (reduces merchant polling), then COD + screen **(Recommended)**
- 3) COD + screen first (finance pain point), then webhooks
- 4) Other (please specify): _______

**Answer**: 2

---

### D1-2: Webhook Event Payload
**Question**: What should the webhook event body contain when a parcel status changes?
- 1) Full parcel object (all fields including history) — simple for merchants
- 2) Minimal event (parcel_id, new status, timestamp, event_id) + merchants fetch details via existing GET endpoint **(Recommended)**
- 3) Delta only (parcel_id, old_status, new_status, timestamp)
- 4) Other (please specify): _______

**Answer**: 2

---

### D1-3: COD Amount Discrepancy Handling
**Question**: If a rider records a COD amount different from the parcel's COD value, should the system accept-and-flag or reject?
- 1) Accept and flag — record what the rider says, let finance see the variance **(Recommended)**
- 2) Reject — rider must record the exact expected amount
- 3) Accept silently — no flagging at record time, only at reconciliation
- 4) Other (please specify): _______

**Answer**: 1

---

### D1-4: Status Transition Enforcement
**Question**: The existing code accepts any status string without validation. Should new code enforce valid transitions?
- 1) Leave as-is — don't change existing behavior (backward compat is absolute) **(Recommended)**
- 2) Add validation but only for new statuses added by this CR
- 3) Add validation with a permissive mode (log but don't reject invalid transitions)
- 4) Other (please specify): _______

**Answer**: 1

---

### D1-5: Webhook Retry Strategy
**Question**: What retry strategy for failed webhook deliveries?
- 1) Fixed intervals (e.g., 30s, 30s, 30s, 30s, 30s) — simple but aggressive
- 2) Exponential backoff (e.g., 10s, 30s, 90s, 270s, 810s) — industry standard **(Recommended)**
- 3) Linear backoff (e.g., 30s, 60s, 90s, 120s, 150s)
- 4) Other (please specify): _______

**Answer**: 2

---

### D1-6: Finance Screen Technology
**Question**: How should the finance reconciliation screen be built? (Must be served by the API, no CDN, no external runtime deps)
- 1) Plain HTML + vanilla JS — zero dependencies, served as static file by FastAPI **(Recommended)**
- 2) Server-side rendered HTML (Jinja2 templates) — Python renders the page
- 3) Minimal JS framework bundled at build time (e.g., preact) — more structure but needs build step
- 4) Other (please specify): _______

**Answer**: 1

---

### D1-7: Personas
**Question**: Should we create detailed personas for the user types?
- 1) Yes — create personas for Merchants, Finance, Riders
- 2) No — user types are clear from the vision document, personas add overhead **(Recommended)**
- 3) Only for Finance (the new user type interacting with the screen)
- 4) Other (please specify): _______

**Answer**: 2

---

### D1-8: Team Size
**Question**: How many developers will work on this project?
- 1) Solo (1 developer) **(Recommended)**
- 2) Small team (2–3)
- 3) Medium team (4–8)
- 4) Large team (9+)

**Answer**: 3

---

## Decisions Summary
<!-- Machine-readable compact summary. Downstream phases: read ONLY this section. -->
- D1-1 Priority: Webhooks first, then COD + screen
- D1-2 Webhook Payload: Minimal event (parcel_id, status, timestamp, event_id) — merchants fetch details via GET
- D1-3 COD Discrepancy: Accept and flag — record rider's amount, show variance at reconciliation
- D1-4 Status Transitions: Leave as-is — no validation changes (backward compat absolute)
- D1-5 Retry Strategy: Exponential backoff (10s, 30s, 90s, 270s, 810s) — max 5 attempts
- D1-6 Finance Screen: Plain HTML + vanilla JS — served as static file by FastAPI, no external deps
- D1-7 Personas: No — user types clear from vision document
- D1-8 Team Size: Medium team (4–8)

## Validation Notes
- ✅ No conflicts detected. Scope is well-bounded (3 feature areas), solo developer with brownfield extension matches feature complexity.
- ✅ No compliance/security concerns requiring additional stories (HMAC signing is in scope as a functional requirement).
- ✅ No integration overload (3 merchants, well-defined contract).
