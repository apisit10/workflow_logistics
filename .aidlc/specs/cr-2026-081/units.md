# Units of Work

## Summary
- **Units**: 3 units — Webhooks, COD Reconciliation, Finance Screen
- **Strategy**: Domain-Driven — units map to business domains
- **Architecture**: Modular Monolith (separate Python modules, shared DB)
- **Story Distribution**: Webhooks: 4 stories, COD: 3 stories, Screen: 3 stories
- **Key Dependencies**: Screen → COD (API), Webhooks → existing status update endpoint (hook)
- **Development Sequence**: Phase 1: Webhooks, Phase 2: COD, Phase 3: Screen

## Overview
Feature decomposed into 3 units for phased sequential delivery by a solo developer.

**Strategy**: Domain-Driven — each unit owns a distinct business domain with clear API boundaries.
**Rationale**: The 3 feature areas (webhook delivery, COD reconciliation, finance UI) have minimal coupling. Webhooks hooks into the existing status update; COD reads existing tables; Screen consumes the COD API. Sequential delivery matches the stated priority (D1-1) and dependency chain.

---

## Unit 1: Webhooks

**Purpose**: Enable merchants to receive signed push notifications on parcel status changes, replacing aggressive polling.
**Priority**: High
**Complexity**: High (background retry, HMAC signing, delivery state machine)
**Stories**: 4 stories — US-001, US-002, US-003, US-004

### Commands
| Command | Description | Actor |
|---|---|---|
| RegisterWebhook | Create/update a webhook subscription for a merchant | Merchant system |
| DispatchEvent | Send signed POST to merchant callback on status change | System (triggered by status update) |
| RetryDelivery | Re-attempt failed delivery with backoff | System (background) |
| QueryDeliveryLog | List delivery attempts for a merchant | Merchant system |

### Domain Model
**Aggregates**: WebhookSubscription (root: Subscription), WebhookDelivery (root: Delivery)
**Entities**: Subscription (merchant_id, callback_url, secret, active), Delivery (event_id, parcel_id, status, attempts, state)
**Value Objects**: EventPayload (event_id, parcel_id, status, timestamp, merchant_id), Signature (hmac_hex)

### Domain Events
**Publishes**: WebhookDispatched — when a delivery attempt is made
**Subscribes**: ParcelStatusChanged (from existing update_status endpoint) — triggers event dispatch

### Dependencies
| Depends On | Type | Description |
|---|---|---|
| Existing `update_status` | Hook (API) | Webhook dispatch is triggered when status changes |
| `parcels` table | Data (read) | Reads merchant_id from parcel to find subscription |

---

## Unit 2: COD Reconciliation

**Purpose**: Provide daily COD summary per rider with 20:00 Bangkok cutoff, variance flagging, and settlement marking.
**Priority**: High
**Complexity**: Medium (timezone logic, aggregation query, settlement state)
**Stories**: 3 stories — US-005, US-006, US-007

### Commands
| Command | Description | Actor |
|---|---|---|
| GetDailySummary | Calculate expected vs recorded per rider for a settlement day | Finance staff |
| MarkSettled | Record that a rider's day has been reconciled | Finance staff |

### Domain Model
**Aggregates**: SettlementDay (root: DaySummary)
**Entities**: RiderSummary (rider_id, date, expected_satang, recorded_satang, variance, missing_collections, flagged, settled)
**Value Objects**: SettlementBoundary (start_utc, end_utc derived from 20:00 BKK cutoff)

### Domain Events
**Publishes**: RiderSettled — when a rider's day is marked settled
**Subscribes**: None

### Dependencies
| Depends On | Type | Description |
|---|---|---|
| `parcels` table | Data (read) | Reads cod_amount, rider_id, status for DELIVERED parcels |
| `status_history` table | Data (read) | Reads DELIVERED timestamp for settlement day boundary |
| `cod_collections` table | Data (read) | Reads recorded amounts per parcel |

---

## Unit 3: Finance Screen

**Purpose**: Provide a browser-based UI for finance staff to view COD reconciliation and mark riders settled.
**Priority**: Medium (builds on COD unit; can be dropped if time runs out — service still works via API)
**Complexity**: Low (static HTML + vanilla JS consuming existing API)
**Stories**: 3 stories — US-008, US-009, US-010

### Commands
| Command | Description | Actor |
|---|---|---|
| LoadSummary | Fetch and display COD summary for selected date | Finance staff (browser) |
| SettleRider | Mark a rider settled via the UI | Finance staff (browser) |

### Domain Model
**Aggregates**: None — UI layer only, no domain logic
**Entities**: None
**Value Objects**: None (consumes COD API responses directly)

### Domain Events
**Publishes**: None
**Subscribes**: None

### Dependencies
| Depends On | Type | Description |
|---|---|---|
| COD Reconciliation (Unit 2) | API | Calls `GET /cod/summary?date=` and `POST /cod/settle` |

---

## Context Map

| Upstream | Downstream | Pattern |
|---|---|---|
| Existing ParcelTrack | Webhooks | Conformist (must not change upstream API) |
| Existing ParcelTrack | COD Reconciliation | Conformist (reads existing tables as-is) |
| COD Reconciliation | Finance Screen | Customer/Supplier (screen consumes COD API) |

---

## Development Sequence

### Phase 1: Webhooks
- [ ] Unit 1: Webhooks — highest business priority (reduces merchant polling); independent of other new units

### Phase 2: COD Reconciliation
- [ ] Unit 2: COD Reconciliation — second priority; reads existing data only; no dependency on Unit 1

### Phase 3: Finance Screen
- [ ] Unit 3: Finance Screen — depends on Unit 2's API; lowest risk to defer if time-constrained
