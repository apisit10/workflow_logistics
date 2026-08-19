# Product

## Summary
ParcelTrack is a last-mile delivery parcel tracking API for Thunder Express (300 riders, ~12k parcels/day, 60% COD). This change request extends it with merchant webhooks, COD reconciliation, and a finance UI screen.

## Overview
Thunder Express operates a ParcelTrack service that handles parcel intake and status tracking for 3 integrated merchant platforms. COD money is currently reconciled on paper a week late (0.4% variance discovered too late), and merchants aggressively poll the status endpoint (~20 req/s) because no push notifications exist. CR-2026-081 adds webhook-based push notifications, same-day COD reconciliation with a 20:00 Bangkok cutoff, and a browser-based finance screen.

## Problem Statement
- COD: Riders collect cash; finance reconciles from paper sheets a week later; variance ~0.4% is discovered too late to act.
- Merchants poll GET /parcels/{id} aggressively because there is no push notification mechanism.
- The original developer left — no documentation exists.

## Target Users

| Type | Description | Primary Goal |
|---|---|---|
| Merchants (systems) | 3 e-commerce platforms already integrated via API | Receive status webhooks; existing API unchanged |
| Finance staff | 5 people who close COD daily at 20:00 | Daily COD summary per rider, variance flagging, mark-settled |
| Riders (mobile app) | 300 riders (existing, no changes needed) | Record COD collection at doorstep (API already exists) |
| Call center | 15 agents (indirect beneficiary) | Fewer WISMO calls due to merchant push notifications |

## Key Features

| Area | Description |
|---|---|
| Merchant status webhooks | Register callback URL + secret; POST signed event on status change; retry with backoff (max 5); delivery log queryable |
| COD reconciliation | Daily summary per rider (expected vs recorded); variance flagging (>50 THB or missing); settlement day = 20:00 BKK cutoff; mark-settled action |
| Finance reconciliation screen | Browser page: pick date, see rider expected vs recorded, problems stand out, mark rider settled |

## Domain Language

| Term | Definition | Example |
|---|---|---|
| COD | Cash on delivery — rider collects cash from recipient | 560 THB collected at doorstep |
| Settlement day | 20:00 BKK on D-1 (inclusive) to 20:00 BKK on D (exclusive) | Delivery at 20:00:00 belongs to next day |
| Variance | Difference between expected COD and recorded collection | -120 THB = rider short |
| Flagged | Variance > 50 THB or any missing collection | R-017: variance -120, flagged |
| WISMO | "Where is my order" — customer call to call center | ~900 calls/day currently |
| Webhook subscription | Merchant registers callback URL + HMAC secret | M-100 → localhost:9410 |
| Webhook delivery | Single POST attempt to merchant callback | Includes signed payload, retry on failure |
| Satang | Thai currency sub-unit; 1 THB = 100 satang | 560 THB = 56000 satang |

## Success Criteria

| Metric | Target |
|---|---|
| Breaking changes to existing endpoints | 0 |
| Webhook delivery success with retries | ≥ 99% |
| COD variance visible by | 20:30 same day |
| GET /cod/summary?date=2026-09-15 | Matches expected-cod-summary.csv exactly |
| GET /cod/summary?date=2026-09-16 | Returns 3 rows proving 20:00 BKK cutoff (not UTC day) |
| Finance screen | Shows same data as CSV, problems highlighted, mark-settled works |

## Constraints & Assumptions

### Constraints
- Backward compatibility absolute — existing endpoints and response shapes unchanged
- Additive DB migrations only (new tables / new columns with defaults)
- New money fields: integer satang, never float
- No message broker — webhooks delivered in-process with retry table
- No external CDN/framework for the screen — served by the API, works offline
- Finance closes COD at 20:00 Asia/Bangkok daily
- Same language/framework/database — no rewrites

### Assumptions
- Rider mobile app validates status transitions on their side (per existing code comment)
- SQLite is adequate for current volumes (~12k parcels/day)
- 3 merchants is the complete set for now
- The existing Float money columns cannot be altered (backward compat) — only new code uses satang

## Existing User Journeys

### Merchant integration (current)
1. Merchant creates parcel via POST /parcels → gets parcel ID
2. Merchant polls GET /parcels/{id} repeatedly to check status → high traffic
3. **Pain point**: No push notification; must poll aggressively

### Rider delivery (current)
1. Rider picks up parcel, app calls PUT /parcels/{id}/status with PICKED_UP
2. Rider delivers, app calls PUT /parcels/{id}/status with DELIVERED
3. Rider collects COD, app calls POST /parcels/{id}/cod
4. **Pain point**: COD amount recorded but not reconciled until weekly paper review

### Finance reconciliation (current)
1. Finance prints paper sheets weekly
2. Manually compares rider cash to expected amounts
3. **Pain point**: Variance discovered a week late; 0.4% unrecoverable

## Project Type
- **Type**: Brownfield
- **Scope**: Feature enhancement (extending existing service)
