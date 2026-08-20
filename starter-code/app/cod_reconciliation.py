"""COD Reconciliation engine.

Computes daily COD summaries per rider using the Bangkok 20:00 cutoff rule:
- Settlement day boundary: 20:00 Bangkok time (13:00 UTC)
- Deliveries before 20:00 BKK belong to that calendar day
- Deliveries at/after 20:00 BKK roll to the next calendar day

Detects discrepancies:
- Missing collections: parcel delivered with COD but no cod_collections record
- Variance: difference between expected COD (from parcels) and recorded (from cod_collections)
- Flagged if: variance exceeds 50 THB or missing collections > 0
"""

from datetime import date, datetime, timedelta

import sqlalchemy as sa

from .db import cod_collections, engine, parcels
from .utils import BANGKOK_TZ, UTC, satang_to_thb, utc_now

# Variance threshold for flagging (in THB)
VARIANCE_THRESHOLD_THB = 50.0


def _settlement_date_for_utc(dt_str: str) -> date:
    """Determine the settlement date for a UTC timestamp string.

    Converts to Bangkok time, then applies the 20:00 cutoff:
    - Before 20:00 BKK → that calendar day
    - At/after 20:00 BKK → next calendar day
    """
    # Parse the naive UTC string (ends in 'Z')
    naive = datetime.fromisoformat(dt_str.rstrip("Z"))
    aware_utc = naive.replace(tzinfo=UTC)
    bkk = aware_utc.astimezone(BANGKOK_TZ)

    if bkk.hour >= 20:
        return (bkk + timedelta(days=1)).date()
    return bkk.date()


def compute_daily_summary(settlement_date: date) -> list[dict]:
    """Compute COD reconciliation summary for a given settlement date.

    Returns a list of rider summaries with:
    - riderId, parcels, expectedTHB, recordedTHB, varianceTHB,
      missingCollections, flagged, reason
    """
    with engine.connect() as conn:
        # Get all DELIVERED parcels with COD > 0
        delivered_rows = conn.execute(
            sa.select(parcels).where(
                parcels.c.status == "DELIVERED",
                parcels.c.cod_amount > 0,
                parcels.c.rider_id != None,  # noqa: E711
            )
        ).mappings().all()

        # Get all COD collections
        collection_rows = conn.execute(
            sa.select(cod_collections)
        ).mappings().all()

    # Filter delivered parcels by settlement date (using updated_at as delivery time)
    day_parcels = []
    for p in delivered_rows:
        if _settlement_date_for_utc(p["updated_at"]) == settlement_date:
            day_parcels.append(p)

    # Filter collections by settlement date (using collected_at)
    day_collections = []
    for c in collection_rows:
        if _settlement_date_for_utc(c["collected_at"]) == settlement_date:
            day_collections.append(c)

    # Build a lookup: parcel_id -> collected amount
    collected_by_parcel: dict[str, float] = {}
    for c in day_collections:
        pid = c["parcel_id"]
        collected_by_parcel[pid] = collected_by_parcel.get(pid, 0.0) + c["amount"]

    # Group parcels by rider
    rider_parcels: dict[str, list[dict]] = {}
    for p in day_parcels:
        rider_id = p["rider_id"]
        if rider_id not in rider_parcels:
            rider_parcels[rider_id] = []
        rider_parcels[rider_id].append(p)

    # Compute summaries
    summaries = []
    for rider_id in sorted(rider_parcels.keys()):
        rp = rider_parcels[rider_id]
        parcel_count = len(rp)
        expected_thb = sum(p["cod_amount"] for p in rp)
        recorded_thb = sum(collected_by_parcel.get(p["id"], 0.0) for p in rp)
        variance_thb = recorded_thb - expected_thb
        missing = sum(1 for p in rp if p["id"] not in collected_by_parcel)

        # Determine if flagged
        reasons = []
        if missing > 0:
            reasons.append(f"{missing} collection(s) not recorded")
        if abs(variance_thb) > VARIANCE_THRESHOLD_THB:
            reasons.append(f"variance {variance_thb:+.0f} THB exceeds {VARIANCE_THRESHOLD_THB:.0f}")

        flagged = len(reasons) > 0

        summaries.append({
            "settlementDate": settlement_date.isoformat(),
            "riderId": rider_id,
            "parcels": parcel_count,
            "expectedTHB": round(expected_thb, 2),
            "recordedTHB": round(recorded_thb, 2),
            "varianceTHB": round(variance_thb, 2),
            "missingCollections": missing,
            "flagged": flagged,
            "reason": "; ".join(reasons) if reasons else "",
        })

    return summaries


def get_rider_detail(settlement_date: date, rider_id: str) -> list[dict]:
    """Get detailed parcel-level COD info for a rider on a settlement date."""
    with engine.connect() as conn:
        delivered_rows = conn.execute(
            sa.select(parcels).where(
                parcels.c.status == "DELIVERED",
                parcels.c.cod_amount > 0,
                parcels.c.rider_id == rider_id,
            )
        ).mappings().all()

        collection_rows = conn.execute(
            sa.select(cod_collections).where(
                cod_collections.c.rider_id == rider_id,
            )
        ).mappings().all()

    # Filter by settlement date
    day_parcels = [
        p for p in delivered_rows
        if _settlement_date_for_utc(p["updated_at"]) == settlement_date
    ]

    # Collections indexed by parcel_id
    collected_by_parcel: dict[str, float] = {}
    for c in collection_rows:
        if _settlement_date_for_utc(c["collected_at"]) == settlement_date:
            pid = c["parcel_id"]
            collected_by_parcel[pid] = collected_by_parcel.get(pid, 0.0) + c["amount"]

    details = []
    for p in day_parcels:
        recorded = collected_by_parcel.get(p["id"], 0.0)
        details.append({
            "parcelId": p["id"],
            "merchantId": p["merchant_id"],
            "codAmountTHB": p["cod_amount"],
            "recordedTHB": recorded,
            "varianceTHB": round(recorded - p["cod_amount"], 2),
            "collected": p["id"] in collected_by_parcel,
        })

    return details
