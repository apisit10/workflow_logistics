"""Webhook subscription management, dispatch, and delivery logic."""

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel

from .db import engine, webhook_deliveries, webhook_subscriptions

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

BACKOFF_SCHEDULE = [0, 10, 30, 90, 270]  # seconds per attempt (max 5)


def now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def compute_signature(payload_bytes: bytes, secret: str) -> str:
    """HMAC-SHA256 signature in GitHub-style format: sha256=<hex>."""
    sig = hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={sig}"


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class SubscriptionIn(BaseModel):
    merchant_id: str
    callback_url: str
    secret: str


# ---------------------------------------------------------------------------
# Subscription endpoints (T2)
# ---------------------------------------------------------------------------


@router.post("/subscriptions", status_code=201)
def create_or_update_subscription(body: SubscriptionIn):
    """Upsert a webhook subscription. Returns 201 if new, 200 if updated."""
    with engine.begin() as conn:
        existing = conn.execute(
            sa.select(webhook_subscriptions).where(
                webhook_subscriptions.c.merchant_id == body.merchant_id
            )
        ).mappings().first()

        if existing:
            conn.execute(
                webhook_subscriptions.update()
                .where(webhook_subscriptions.c.merchant_id == body.merchant_id)
                .values(
                    callback_url=body.callback_url,
                    secret=body.secret,
                    active=True,
                    updated_at=now(),
                )
            )
            # Return 200 for update — override the default 201
            from starlette.responses import JSONResponse

            return JSONResponse(
                content={
                    "merchant_id": body.merchant_id,
                    "callback_url": body.callback_url,
                    "active": True,
                    "updated_at": now(),
                },
                status_code=200,
            )

        conn.execute(
            webhook_subscriptions.insert().values(
                merchant_id=body.merchant_id,
                callback_url=body.callback_url,
                secret=body.secret,
                active=True,
                created_at=now(),
                updated_at=now(),
            )
        )
    return {
        "merchant_id": body.merchant_id,
        "callback_url": body.callback_url,
        "active": True,
        "created_at": now(),
    }


@router.get("/subscriptions/{merchant_id}")
def get_subscription(merchant_id: str):
    """Get subscription details (secret excluded)."""
    with engine.connect() as conn:
        row = conn.execute(
            sa.select(webhook_subscriptions).where(
                webhook_subscriptions.c.merchant_id == merchant_id
            )
        ).mappings().first()

    if not row:
        raise HTTPException(404, "subscription not found")

    return {
        "merchant_id": row["merchant_id"],
        "callback_url": row["callback_url"],
        "active": row["active"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# ---------------------------------------------------------------------------
# Delivery log endpoint (T5 — Dev B scope, stub for now)
# ---------------------------------------------------------------------------


@router.get("/deliveries")
def list_deliveries(
    merchant_id: str = Query(..., description="Filter by merchant"),
    parcel_id: str | None = Query(None, description="Filter by parcel (optional)"),
):
    """Query webhook delivery log."""
    with engine.connect() as conn:
        query = sa.select(webhook_deliveries).where(
            webhook_deliveries.c.merchant_id == merchant_id
        )
        if parcel_id:
            query = query.where(webhook_deliveries.c.parcel_id == parcel_id)
        query = query.order_by(webhook_deliveries.c.id.desc())
        rows = conn.execute(query).mappings().all()

    return [
        {
            "event_id": r["event_id"],
            "parcel_id": r["parcel_id"],
            "merchant_id": r["merchant_id"],
            "status": r["status"],
            "state": r["state"],
            "attempts": r["attempts"],
            "last_http_status": r["last_http_status"],
            "created_at": r["created_at"],
            "delivered_at": r["delivered_at"],
            "failed_at": r["failed_at"],
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Dispatch + Delivery logic (T3)
# ---------------------------------------------------------------------------


def dispatch_webhook(parcel_id: str, status: str, merchant_id: str) -> None:
    """Create webhook event and fire first delivery attempt.

    Called as a BackgroundTask from update_status.
    """
    with engine.begin() as conn:
        sub = conn.execute(
            sa.select(webhook_subscriptions).where(
                webhook_subscriptions.c.merchant_id == merchant_id,
                webhook_subscriptions.c.active == True,  # noqa: E712
            )
        ).mappings().first()

        if not sub:
            return  # no active subscription for this merchant

        event_id = str(uuid.uuid4())
        timestamp = now()
        payload = {
            "event_id": event_id,
            "parcel_id": parcel_id,
            "status": status,
            "timestamp": timestamp,
            "merchant_id": merchant_id,
        }
        payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)

        conn.execute(
            webhook_deliveries.insert().values(
                event_id=event_id,
                merchant_id=merchant_id,
                parcel_id=parcel_id,
                status=status,
                payload=payload_json,
                state="pending",
                attempts=0,
                max_attempts=5,
                next_attempt_at=timestamp,
                created_at=timestamp,
            )
        )

    # Fire first attempt synchronously in background task context
    # (we're already in a background thread from FastAPI BackgroundTasks)
    _run_attempt_sync(merchant_id, event_id)


def _run_attempt_sync(merchant_id: str, event_id: str) -> None:
    """Run attempt_delivery in an asyncio event loop (for BackgroundTasks context)."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # We're in an async context — schedule as a coroutine
            asyncio.ensure_future(_attempt_with_retries(event_id))
        else:
            loop.run_until_complete(_attempt_with_retries(event_id))
    except RuntimeError:
        # No event loop — create one
        asyncio.run(_attempt_with_retries(event_id))


async def _attempt_with_retries(event_id: str) -> None:
    """Attempt delivery, retrying with exponential backoff on failure."""
    with engine.connect() as conn:
        delivery = conn.execute(
            sa.select(webhook_deliveries).where(
                webhook_deliveries.c.event_id == event_id
            )
        ).mappings().first()

    if not delivery:
        logger.error(f"Delivery not found for event_id={event_id}")
        return

    delivery_id = delivery["id"]
    max_attempts = delivery["max_attempts"]

    for attempt_num in range(delivery["attempts"], max_attempts):
        # Wait for backoff delay (0 on first attempt)
        delay = BACKOFF_SCHEDULE[attempt_num] if attempt_num < len(BACKOFF_SCHEDULE) else BACKOFF_SCHEDULE[-1]
        if delay > 0:
            await asyncio.sleep(delay)

        success = await _attempt_delivery(delivery_id, attempt_num + 1)
        if success:
            return

    # All attempts exhausted — mark as failed
    with engine.begin() as conn:
        conn.execute(
            webhook_deliveries.update()
            .where(webhook_deliveries.c.id == delivery_id)
            .values(state="failed", failed_at=now())
        )
    logger.warning(f"Webhook delivery failed permanently: event_id={event_id}")


async def _attempt_delivery(delivery_id: int, attempt_number: int) -> bool:
    """Make a single delivery attempt. Returns True if successful."""
    with engine.connect() as conn:
        delivery = conn.execute(
            sa.select(webhook_deliveries).where(webhook_deliveries.c.id == delivery_id)
        ).mappings().first()

        if not delivery:
            return False

        sub = conn.execute(
            sa.select(webhook_subscriptions).where(
                webhook_subscriptions.c.merchant_id == delivery["merchant_id"]
            )
        ).mappings().first()

        if not sub:
            return False

    payload_bytes = delivery["payload"].encode()
    signature = compute_signature(payload_bytes, sub["secret"])

    # Update state to attempting
    with engine.begin() as conn:
        conn.execute(
            webhook_deliveries.update()
            .where(webhook_deliveries.c.id == delivery_id)
            .values(state="attempting", attempts=attempt_number)
        )

    # Make HTTP request
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                sub["callback_url"],
                content=payload_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-Tex-Signature": signature,
                },
            )

        http_status = response.status_code

        if 200 <= http_status < 300:
            # Success
            with engine.begin() as conn:
                conn.execute(
                    webhook_deliveries.update()
                    .where(webhook_deliveries.c.id == delivery_id)
                    .values(
                        state="delivered",
                        last_http_status=http_status,
                        delivered_at=now(),
                        next_attempt_at=None,
                    )
                )
            logger.info(f"Webhook delivered: delivery_id={delivery_id}, status={http_status}")
            return True
        else:
            # Non-2xx response
            with engine.begin() as conn:
                next_at = _calc_next_attempt_at(attempt_number)
                conn.execute(
                    webhook_deliveries.update()
                    .where(webhook_deliveries.c.id == delivery_id)
                    .values(
                        state="retrying",
                        last_http_status=http_status,
                        last_error=f"HTTP {http_status}",
                        next_attempt_at=next_at,
                    )
                )
            logger.warning(f"Webhook delivery failed: delivery_id={delivery_id}, HTTP {http_status}")
            return False

    except Exception as exc:
        # Connection error, timeout, etc.
        with engine.begin() as conn:
            next_at = _calc_next_attempt_at(attempt_number)
            conn.execute(
                webhook_deliveries.update()
                .where(webhook_deliveries.c.id == delivery_id)
                .values(
                    state="retrying",
                    last_http_status=None,
                    last_error=str(exc)[:500],
                    next_attempt_at=next_at,
                )
            )
        logger.warning(f"Webhook delivery error: delivery_id={delivery_id}, error={exc}")
        return False


def _calc_next_attempt_at(current_attempt: int) -> str | None:
    """Calculate next_attempt_at based on backoff schedule."""
    if current_attempt >= len(BACKOFF_SCHEDULE):
        return None
    delay = BACKOFF_SCHEDULE[current_attempt]
    from datetime import timedelta

    next_time = datetime.utcnow() + timedelta(seconds=delay)
    return next_time.isoformat() + "Z"


# ---------------------------------------------------------------------------
# Startup recovery (T4)
# ---------------------------------------------------------------------------


async def retry_pending_deliveries() -> None:
    """Re-queue stuck deliveries on startup."""
    with engine.connect() as conn:
        stuck = conn.execute(
            sa.select(webhook_deliveries).where(
                webhook_deliveries.c.state.in_(["pending", "retrying"]),
                webhook_deliveries.c.attempts < webhook_deliveries.c.max_attempts,
            )
        ).mappings().all()

    if not stuck:
        logger.info("No pending webhook deliveries to retry on startup.")
        return

    logger.info(f"Retrying {len(stuck)} pending webhook deliveries on startup.")
    for delivery in stuck:
        asyncio.ensure_future(_attempt_with_retries(delivery["event_id"]))
