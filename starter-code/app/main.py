import logging
import re

import sqlalchemy as sa
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, field_validator

from .db import (
    cod_collections, engine, init_db, next_parcel_id, parcels,
    status_history, webhook_deliveries, webhook_subscriptions,
)
from .cod_reconciliation import compute_daily_summary, get_rider_detail
from .status import is_valid_status, is_valid_transition
from .utils import thb_to_satang, utc_now_iso
from .webhooks import enqueue_status_change, start_worker

logger = logging.getLogger(__name__)

app = FastAPI(title="ParcelTrack", version="1.4.2")
init_db()


@app.on_event("startup")
def _startup():
    start_worker()


# ─── Validation patterns ───────────────────────────────────────────────────────
_MERCHANT_ID_RE = re.compile(r"^M-\d{3,}$")          # M-100, M-113, M-121 etc.
_PHONE_RE = re.compile(r"^0[689]\d{8}$")             # Thai mobile: 08x, 09x, 06x (10 digits)
_RIDER_ID_RE = re.compile(r"^R-\d{3,}$")             # R-001, R-005 etc.


class ParcelIn(BaseModel):
    merchant_id: str
    recipient_name: str
    recipient_phone: str
    address: str
    district: str
    cod_amount: float = 0.0

    @field_validator("merchant_id")
    @classmethod
    def validate_merchant_id(cls, v: str) -> str:
        if not _MERCHANT_ID_RE.match(v):
            raise ValueError("merchant_id must match format M-XXX (e.g. M-100)")
        return v

    @field_validator("recipient_phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        if not _PHONE_RE.match(v):
            raise ValueError("recipient_phone must be a 10-digit Thai mobile number (e.g. 0812345678)")
        return v

    @field_validator("recipient_name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("recipient_name cannot be empty")
        return v.strip()

    @field_validator("address")
    @classmethod
    def validate_address(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("address cannot be empty")
        return v.strip()

    @field_validator("district")
    @classmethod
    def validate_district(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("district cannot be empty")
        return v.strip()

    @field_validator("cod_amount")
    @classmethod
    def validate_cod_amount(cls, v: float) -> float:
        if v < 0:
            raise ValueError("cod_amount must be >= 0")
        return v


class StatusIn(BaseModel):
    status: str
    note: str | None = None
    rider_id: str | None = None

    @field_validator("rider_id")
    @classmethod
    def validate_rider_id(cls, v: str | None) -> str | None:
        if v is not None and not _RIDER_ID_RE.match(v):
            raise ValueError("rider_id must match format R-XXX (e.g. R-001)")
        return v


class CodIn(BaseModel):
    rider_id: str
    amount: float

    @field_validator("rider_id")
    @classmethod
    def validate_rider_id(cls, v: str) -> str:
        if not _RIDER_ID_RE.match(v):
            raise ValueError("rider_id must match format R-XXX (e.g. R-001)")
        return v

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("amount must be > 0")
        return v


@app.post("/parcels", status_code=201)
def create_parcel(body: ParcelIn):
    with engine.begin() as conn:
        pid = next_parcel_id(conn)
        conn.execute(parcels.insert().values(
            id=pid, merchant_id=body.merchant_id, recipient_name=body.recipient_name,
            recipient_phone=body.recipient_phone, address=body.address, district=body.district,
            cod_amount=body.cod_amount, cod_amount_satang=thb_to_satang(body.cod_amount),
            status="CREATED", rider_id=None,
            created_at=utc_now_iso(), updated_at=utc_now_iso(),
        ))
        conn.execute(status_history.insert().values(parcel_id=pid, status="CREATED", note=None, at=utc_now_iso()))
    return {"id": pid, "status": "CREATED"}


@app.get("/parcels/{parcel_id}")
def get_parcel(parcel_id: str):
    with engine.connect() as conn:
        row = conn.execute(sa.select(parcels).where(parcels.c.id == parcel_id)).mappings().first()
        if not row:
            raise HTTPException(404, "parcel not found")
        hist = conn.execute(
            sa.select(status_history).where(status_history.c.parcel_id == parcel_id).order_by(status_history.c.id)
        ).mappings().all()
    return {**dict(row), "history": [dict(h) for h in hist]}


@app.put("/parcels/{parcel_id}/status")
def update_status(parcel_id: str, body: StatusIn):
    with engine.begin() as conn:
        row = conn.execute(sa.select(parcels).where(parcels.c.id == parcel_id)).mappings().first()
        if not row:
            raise HTTPException(404, "parcel not found")

        current_status = row["status"]
        target_status = body.status

        # Validate: target status must be a recognised value
        if not is_valid_status(target_status):
            logger.warning(
                "Unknown status '%s' received for parcel %s (current: %s). "
                "Possible rider app sending unrecognised value.",
                target_status, parcel_id, current_status,
            )
            raise HTTPException(
                422,
                detail=f"Invalid status '{target_status}'. "
                       f"Must be one of: CREATED, PICKED_UP, OUT_FOR_DELIVERY, "
                       f"DELIVERED, FAILED_DELIVERY, RETURNED, CANCELLED.",
            )

        # Validate: transition must be allowed by the state machine
        if not is_valid_transition(current_status, target_status):
            logger.warning(
                "Invalid transition %s -> %s for parcel %s. Rejected.",
                current_status, target_status, parcel_id,
            )
            raise HTTPException(
                409,
                detail=f"Cannot transition from '{current_status}' to '{target_status}'.",
            )

        values = {"status": target_status, "updated_at": utc_now_iso()}
        if body.rider_id:
            values["rider_id"] = body.rider_id
        conn.execute(parcels.update().where(parcels.c.id == parcel_id).values(**values))
        conn.execute(status_history.insert().values(
            parcel_id=parcel_id, status=target_status, note=body.note, at=utc_now_iso(),
        ))

        # Enqueue webhook notifications for the merchant's subscriptions
        enqueue_status_change(
            conn,
            parcel_id=parcel_id,
            merchant_id=row["merchant_id"],
            status=target_status,
            parcel_data={
                "parcel_id": parcel_id,
                "merchant_id": row["merchant_id"],
                "recipient_name": row["recipient_name"],
                "district": row["district"],
                "cod_amount": row["cod_amount"],
                "previous_status": current_status,
                "new_status": target_status,
                "rider_id": body.rider_id or row["rider_id"],
            },
        )

    return {"id": parcel_id, "status": target_status}


@app.post("/parcels/{parcel_id}/cod", status_code=201)
def record_cod(parcel_id: str, body: CodIn):
    with engine.begin() as conn:
        row = conn.execute(sa.select(parcels).where(parcels.c.id == parcel_id)).mappings().first()
        if not row:
            raise HTTPException(404, "parcel not found")
        conn.execute(cod_collections.insert().values(
            parcel_id=parcel_id, rider_id=body.rider_id, amount=body.amount,
            amount_satang=thb_to_satang(body.amount), collected_at=utc_now_iso(),
        ))
    return {"ok": True}


@app.get("/riders/{rider_id}/parcels")
def rider_parcels(rider_id: str, page: int = 1, page_size: int = 20):
    """List parcels assigned to a rider with pagination."""
    if page < 1:
        page = 1
    if page_size < 1 or page_size > 100:
        page_size = 20
    offset = (page - 1) * page_size

    with engine.connect() as conn:
        # Get total count
        total = conn.execute(
            sa.select(sa.func.count()).select_from(parcels).where(parcels.c.rider_id == rider_id)
        ).scalar_one()

        rows = conn.execute(
            sa.select(parcels)
            .where(parcels.c.rider_id == rider_id)
            .order_by(parcels.c.created_at.desc())
            .limit(page_size)
            .offset(offset)
        ).mappings().all()

    return {
        "data": [dict(r) for r in rows],
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": (total + page_size - 1) // page_size if total > 0 else 0,
        },
    }


# ─── Webhook Management Endpoints ─────────────────────────────────────────────

class WebhookSubscriptionIn(BaseModel):
    merchant_id: str
    url: str
    secret: str
    events: list[str] = ["status_change"]

    @field_validator("merchant_id")
    @classmethod
    def validate_merchant_id(cls, v: str) -> str:
        if not _MERCHANT_ID_RE.match(v):
            raise ValueError("merchant_id must match format M-XXX (e.g. M-100)")
        return v

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith(("https://", "http://")):
            raise ValueError("url must start with https:// or http://")
        return v

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, v: str) -> str:
        if len(v) < 16:
            raise ValueError("secret must be at least 16 characters for security")
        return v

    @field_validator("events")
    @classmethod
    def validate_events(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("events must contain at least one event type")
        allowed = {"status_change"}
        for event in v:
            if event not in allowed:
                raise ValueError(f"Unknown event type '{event}'. Allowed: {allowed}")
        return v


@app.post("/webhooks/subscriptions", status_code=201)
def create_webhook_subscription(body: WebhookSubscriptionIn):
    """Register a new webhook subscription for a merchant."""
    events_str = ",".join(body.events)
    with engine.begin() as conn:
        result = conn.execute(webhook_subscriptions.insert().values(
            merchant_id=body.merchant_id,
            url=body.url,
            secret=body.secret,
            events=events_str,
            active=True,
            created_at=utc_now_iso(),
        ))
        sub_id = result.inserted_primary_key[0]
    return {"id": sub_id, "merchant_id": body.merchant_id, "url": body.url, "events": body.events, "active": True}


@app.get("/webhooks/subscriptions")
def list_webhook_subscriptions(merchant_id: str | None = None, page: int = 1, page_size: int = 20):
    """List webhook subscriptions, optionally filtered by merchant_id."""
    if page < 1:
        page = 1
    if page_size < 1 or page_size > 100:
        page_size = 20
    offset = (page - 1) * page_size

    with engine.connect() as conn:
        base_filter = sa.select(webhook_subscriptions)
        count_query = sa.select(sa.func.count()).select_from(webhook_subscriptions)
        if merchant_id:
            base_filter = base_filter.where(webhook_subscriptions.c.merchant_id == merchant_id)
            count_query = count_query.where(webhook_subscriptions.c.merchant_id == merchant_id)

        total = conn.execute(count_query).scalar_one()
        rows = conn.execute(
            base_filter.order_by(webhook_subscriptions.c.id).limit(page_size).offset(offset)
        ).mappings().all()

    return {
        "data": [
            {
                "id": r["id"],
                "merchant_id": r["merchant_id"],
                "url": r["url"],
                "events": r["events"].split(","),
                "active": r["active"],
                "created_at": r["created_at"],
            }
            for r in rows
        ],
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": (total + page_size - 1) // page_size if total > 0 else 0,
        },
    }


@app.delete("/webhooks/subscriptions/{subscription_id}")
def delete_webhook_subscription(subscription_id: int):
    """Deactivate a webhook subscription (soft delete)."""
    with engine.begin() as conn:
        row = conn.execute(
            sa.select(webhook_subscriptions).where(webhook_subscriptions.c.id == subscription_id)
        ).mappings().first()
        if not row:
            raise HTTPException(404, "subscription not found")
        conn.execute(
            webhook_subscriptions.update()
            .where(webhook_subscriptions.c.id == subscription_id)
            .values(active=False)
        )
    return {"id": subscription_id, "active": False}


@app.get("/webhooks/deliveries")
def list_webhook_deliveries(parcel_id: str | None = None, status: str | None = None, page: int = 1, page_size: int = 50):
    """List webhook deliveries, optionally filtered by parcel_id or status."""
    if page < 1:
        page = 1
    if page_size < 1 or page_size > 100:
        page_size = 50
    offset = (page - 1) * page_size

    with engine.connect() as conn:
        base_filter = sa.select(webhook_deliveries)
        count_query = sa.select(sa.func.count()).select_from(webhook_deliveries)
        if parcel_id:
            base_filter = base_filter.where(webhook_deliveries.c.parcel_id == parcel_id)
            count_query = count_query.where(webhook_deliveries.c.parcel_id == parcel_id)
        if status:
            base_filter = base_filter.where(webhook_deliveries.c.status == status)
            count_query = count_query.where(webhook_deliveries.c.status == status)

        total = conn.execute(count_query).scalar_one()
        rows = conn.execute(
            base_filter.order_by(webhook_deliveries.c.id.desc()).limit(page_size).offset(offset)
        ).mappings().all()

    return {
        "data": [dict(r) for r in rows],
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": (total + page_size - 1) // page_size if total > 0 else 0,
        },
    }


# ─── Finance / COD Reconciliation Endpoints ────────────────────────────────────

@app.get("/finance/cod-summary")
def finance_cod_summary(date: str):
    """Get COD reconciliation summary for a settlement date.

    Query param `date` must be ISO format (YYYY-MM-DD).
    Returns per-rider summary with expected/recorded/variance and flags.
    """
    from datetime import date as date_type
    try:
        settlement_date = date_type.fromisoformat(date)
    except ValueError:
        raise HTTPException(422, detail="Invalid date format. Use YYYY-MM-DD.")

    summaries = compute_daily_summary(settlement_date)
    return {
        "settlementDate": date,
        "riders": summaries,
        "totalRiders": len(summaries),
        "flaggedCount": sum(1 for s in summaries if s["flagged"]),
    }


@app.get("/finance/cod-summary/{rider_id}")
def finance_cod_rider_detail(rider_id: str, date: str):
    """Get parcel-level COD detail for a specific rider on a settlement date."""
    from datetime import date as date_type
    try:
        settlement_date = date_type.fromisoformat(date)
    except ValueError:
        raise HTTPException(422, detail="Invalid date format. Use YYYY-MM-DD.")

    details = get_rider_detail(settlement_date, rider_id)
    total_expected = sum(d["codAmountTHB"] for d in details)
    total_recorded = sum(d["recordedTHB"] for d in details)

    return {
        "settlementDate": date,
        "riderId": rider_id,
        "parcels": details,
        "totalExpectedTHB": round(total_expected, 2),
        "totalRecordedTHB": round(total_recorded, 2),
        "totalVarianceTHB": round(total_recorded - total_expected, 2),
    }
