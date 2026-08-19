# Decomposition Decisions

## Context Summary
- **Project**: ParcelTrack CR-2026-081 — 10 stories across 3 areas (Webhooks, COD, Screen)
- **Stack**: Python 3.12 / FastAPI / SQLAlchemy Core / SQLite (brownfield, single module)
- **Team**: Solo developer
- **Priority**: Webhooks first → COD → Screen (per D1-1)
- **Architecture**: Flat monolith (all routes in main.py, all tables in db.py)
- **Key constraint**: Existing endpoints unchanged; additive only

---

## Decision Questions

### D2-1: Decomposition Need
**Question**: Should this project be decomposed into separate units, or delivered as a single unit?
- 1) Single unit — 10 stories is manageable, all in the same service **(Recommended against — 3 distinct domains)**
- 2) Decompose into units — clear domain boundaries exist (webhooks, COD, screen) **(Recommended)**
- 3) Skip decomposition — go straight to design

**Answer**: 2

---

### D2-2: Architecture Pattern
**Question**: How should the units be organized architecturally? (Existing codebase is a flat monolith)
- 1) Modular Monolith — units as separate Python modules within the same app, shared DB **(Recommended)**
- 2) Microservices — separate deployable services per unit
- 3) Single module — keep everything in main.py as-is, just add more routes
- 4) Other (please specify): _______

**Answer**: 1

---

### D2-3: Decomposition Strategy
**Question**: What strategy should drive the unit boundaries?
- 1) Domain-Driven — units map to business domains (webhook delivery, COD finance, user interface) **(Recommended)**
- 2) Layer-Based — split by technical layer (API, business logic, data access)
- 3) User Journey-Based — one unit per user type interaction
- 4) Hybrid: _______

**Answer**: 1

---

### D2-4: Foundation Unit
**Question**: Should there be a foundation/shared unit for common concerns (DB schema additions, shared utilities)?
- 1) Yes — separate foundation unit for new tables, shared helpers, then feature units build on it
- 2) No — each unit owns its own tables and utilities; shared DB schema is implicit **(Recommended)**
- 3) Minimal shared — only the new table definitions in db.py, no separate unit

**Answer**: 2

---

### D2-5: Unit Proposals
**Question**: Review the proposed unit breakdown and story assignments:

**Unit A: Webhooks** (US-001, US-002, US-003, US-004)
- Webhook subscription registration
- Event dispatch with HMAC signing
- Retry with exponential backoff
- Delivery log query

**Unit B: COD Reconciliation** (US-005, US-006, US-007)
- Daily summary endpoint with 20:00 BKK cutoff
- Settlement day boundary logic
- Mark-settled action

**Unit C: Finance Screen** (US-008, US-009, US-010)
- HTML page served by FastAPI
- Date picker + summary table
- Problem highlighting + settle button

- 1) Accept as proposed — 3 units with clear boundaries **(Recommended)**
- 2) Merge B + C — COD and Screen are tightly coupled
- 3) Split A into registration + delivery units
- 4) Other (please specify): _______

**Answer**: 1

---

### D2-6: Development Sequence
**Question**: In what order should units be developed?
- 1) A → B → C (Webhooks → COD → Screen) — matches business priority and dependency chain **(Recommended)**
- 2) B → A → C (COD → Webhooks → Screen) — solves finance pain first
- 3) All in parallel (not feasible for solo developer)
- 4) Other (please specify): _______

**Answer**: 1

---

## Decisions Summary
<!-- Machine-readable compact summary. Downstream phases: read ONLY this section. -->
- D2-1 Decomposition: Yes — decompose into units (3 distinct domains)
- D2-2 Architecture: Modular Monolith — units as separate Python modules, shared DB
- D2-3 Strategy: Domain-Driven — units map to business domains
- D2-4 Foundation: No separate foundation unit — each unit owns its tables
- D2-5 Units: 3 units accepted — Webhooks (US-001–004), COD (US-005–007), Screen (US-008–010)
- D2-6 Sequence: A → B → C (Webhooks → COD → Screen)

## Validation Notes
- ✅ No conflicts. 3 units for 10 stories is well-balanced (4/3/3). No circular dependencies. Solo developer + sequential delivery is coherent.
