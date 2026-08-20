"""COD Reconciliation endpoints (Dev C).

GET /cod/summary?date=YYYY-MM-DD
POST /cod/settle

Settlement day boundary:
  Settlement Day D starts at 20:00 BKK on D-1 (inclusive) = 13:00 UTC on D-1
  Settlement Day D ends at 20:00 BKK on D (exclusive) = 13:00 UTC on D
  Delivery at exactly 20:00:00 BKK → belongs to NEXT day
"""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .db import cod_collections, cod_settlements, engine, parcels, status_history

cod_router = APIRouter(prefix="/cod", tags=["cod"])

# Bangkok timezone offset
BKK = timezone(timedelta(hours=7))


def _settlement_boundaries(date_str: str) -> tuple[str, str]:
    """Return (start_utc, end_utc) ISO strings for a settlement day.

    Settlement Day D:
      Start: D-1 at 20:00 BKK = D-1 at 13:00 UTC (inclusive)
      End:   D at 20:00 BKK = D at 13:00 UTC (exclusive)
    """
    # Parse date
    d = datetime.strptime(date_str, "%Y-%m-%d").date()

    # Start: previous day 13:00 UTC
    start = datetime(d.year, d.month, d.day, 13, 0, 0, tzinfo=timezone.utc) - timedelta(days=1)
    # End: this day 13:00 UTC
    end = datetime(d.year, d.month, d.day, 13, 0, 0, tzinfo=timezone.utc)

    start_str = start.strftime("%Y-%m-%dT%H:%M:%S") + "Z"
    end_str = end.strftime("%Y-%m-%dT%H:%M:%S") + "Z"
    return start_str, end_str


@cod_router.get("/summary")
def cod_summary(date: str):
    """Get COD reconciliation summary for a settlement date.

    Returns per-rider: parcels, expected_thb, recorded_thb, variance_thb,
    missing_collections, flagged, settled.
    """
    # Validate date format
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(422, "Invalid date format. Use YYYY-MM-DD.")

    start_utc, end_utc = _settlement_boundaries(date)

    with engine.connect() as conn:
        # Find parcels delivered in this settlement day window
        # Join parcels with status_history where status=DELIVERED and at is in range
        delivered_query = (
            sa.select(
                parcels.c.id,
                parcels.c.rider_id,
                parcels.c.cod_amount,
            )
            .select_from(
                parcels.join(
                    status_history,
                    sa.and_(
                        status_history.c.parcel_id == parcels.c.id,
                        status_history.c.status == "DELIVERED",
                    ),
                )
            )
            .where(
                parcels.c.cod_amount > 0,
                parcels.c.rider_id != None,  # noqa: E711
                status_history.c.at >= start_utc,
                status_history.c.at < end_utc,
            )
        )
        delivered_rows = conn.execute(delivered_query).mappings().all()

        if not delivered_rows:
            return []

        # Get parcel IDs for this window
        parcel_ids = [r["id"] for r in delivered_rows]

        # Get COD collections for these parcels
        collections = conn.execute(
            sa.select(cod_collections.c.parcel_id, cod_collections.c.amount)
            .where(cod_collections.c.parcel_id.in_(parcel_ids))
        ).mappings().all()

        # Get settlements for this date
        settlements = conn.execute(
            sa.select(cod_settlements.c.rider_id)
            .where(cod_settlements.c.date == date)
        ).mappings().all()
        settled_riders = {s["rider_id"] for s in settlements}

    # Build collection lookup: parcel_id -> total collected
    collected_by_parcel: dict[str, float] = {}
    for c in collections:
        pid = c["parcel_id"]
        collected_by_parcel[pid] = collected_by_parcel.get(pid, 0.0) + c["amount"]

    # Group by rider
    rider_data: dict[str, list] = {}
    for row in delivered_rows:
        rid = row["rider_id"]
        if rid not in rider_data:
            rider_data[rid] = []
        rider_data[rid].append(row)

    # Compute summary per rider
    result = []
    for rider_id in sorted(rider_data.keys()):
        rider_parcels = rider_data[rider_id]
        parcel_count = len(rider_parcels)
        expected = sum(p["cod_amount"] for p in rider_parcels)
        recorded = sum(collected_by_parcel.get(p["id"], 0.0) for p in rider_parcels)
        variance = recorded - expected
        missing = sum(1 for p in rider_parcels if p["id"] not in collected_by_parcel)

        # Flag if variance > 50 THB or missing collections
        flagged = abs(variance) > 50 or missing > 0

        result.append({
            "rider_id": rider_id,
            "parcels": parcel_count,
            "expected_thb": round(expected),
            "recorded_thb": round(recorded),
            "variance_thb": round(variance),
            "missing_collections": missing,
            "flagged": flagged,
            "settled": rider_id in settled_riders,
        })

    return result


class SettleIn(BaseModel):
    rider_id: str
    date: str


@cod_router.get("/summary/{rider_id}")
def cod_rider_detail(rider_id: str, date: str):
    """Get parcel-level COD detail for a specific rider on a settlement date."""
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(422, "Invalid date format. Use YYYY-MM-DD.")

    start_utc, end_utc = _settlement_boundaries(date)

    with engine.connect() as conn:
        # Get delivered parcels for this rider in settlement window
        delivered_query = (
            sa.select(
                parcels.c.id,
                parcels.c.merchant_id,
                parcels.c.recipient_name,
                parcels.c.district,
                parcels.c.address,
                parcels.c.cod_amount,
                status_history.c.at.label("delivered_at"),
            )
            .select_from(
                parcels.join(
                    status_history,
                    sa.and_(
                        status_history.c.parcel_id == parcels.c.id,
                        status_history.c.status == "DELIVERED",
                    ),
                )
            )
            .where(
                parcels.c.cod_amount > 0,
                parcels.c.rider_id == rider_id,
                status_history.c.at >= start_utc,
                status_history.c.at < end_utc,
            )
            .order_by(status_history.c.at)
        )
        delivered_rows = conn.execute(delivered_query).mappings().all()

        if not delivered_rows:
            return []

        parcel_ids = [r["id"] for r in delivered_rows]

        # Get COD collections
        collections = conn.execute(
            sa.select(cod_collections.c.parcel_id, cod_collections.c.amount)
            .where(cod_collections.c.parcel_id.in_(parcel_ids))
        ).mappings().all()

        # Get status history for all parcels
        history_rows = conn.execute(
            sa.select(status_history.c.parcel_id, status_history.c.status, status_history.c.at)
            .where(status_history.c.parcel_id.in_(parcel_ids))
            .order_by(status_history.c.id)
        ).mappings().all()

    # Build collection lookup
    collected_by_parcel: dict[str, float] = {}
    for c in collections:
        pid = c["parcel_id"]
        collected_by_parcel[pid] = collected_by_parcel.get(pid, 0.0) + c["amount"]

    # Build history lookup: parcel_id -> list of {status, at}
    history_by_parcel: dict[str, list] = {}
    for h in history_rows:
        pid = h["parcel_id"]
        if pid not in history_by_parcel:
            history_by_parcel[pid] = []
        history_by_parcel[pid].append({"status": h["status"], "at": h["at"]})

    # Build response
    result = []
    for row in delivered_rows:
        recorded = collected_by_parcel.get(row["id"], 0.0)
        result.append({
            "parcel_id": row["id"],
            "merchant_id": row["merchant_id"],
            "recipient_name": row["recipient_name"],
            "district": row["district"],
            "address": row["address"],
            "cod_amount_thb": round(row["cod_amount"]),
            "recorded_thb": round(recorded),
            "variance_thb": round(recorded - row["cod_amount"]),
            "collected": row["id"] in collected_by_parcel,
            "delivered_at": row["delivered_at"],
            "history": history_by_parcel.get(row["id"], []),
        })

    return result


@cod_router.post("/settle")
def cod_settle(body: SettleIn):
    """Mark a rider's settlement day as settled. Idempotent."""
    # Validate date
    try:
        datetime.strptime(body.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(422, "Invalid date format. Use YYYY-MM-DD.")

    now_str = datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z"

    with engine.begin() as conn:
        # Check if already settled (idempotent)
        existing = conn.execute(
            sa.select(cod_settlements).where(
                cod_settlements.c.rider_id == body.rider_id,
                cod_settlements.c.date == body.date,
            )
        ).mappings().first()

        if existing:
            return {"ok": True, "rider_id": body.rider_id, "date": body.date}

        conn.execute(cod_settlements.insert().values(
            rider_id=body.rider_id,
            date=body.date,
            settled_at=now_str,
        ))

    return {"ok": True, "rider_id": body.rider_id, "date": body.date}
