"""Webhook delivery engine.

Responsibilities:
1. Enqueue webhook deliveries when a parcel status changes.
2. Background worker that scans pending deliveries every 5 seconds.
3. Deliver with HMAC-SHA256 signature (X-Tex-Signature header).
4. Retry with exponential backoff: 10s, 30s, 90s, 270s, 810s (5 attempts max).
"""

import hashlib
import hmac
import json
import logging
import threading
from datetime import timedelta

import httpx
import sqlalchemy as sa

from .db import engine, webhook_deliveries, webhook_subscriptions
from .utils import utc_now, utc_now_iso

logger = logging.getLogger(__name__)

# Retry backoff intervals in seconds: 10, 30, 90, 270, 810
BACKOFF_BASE = 10
BACKOFF_MULTIPLIER = 3
MAX_ATTEMPTS = 5
POLL_INTERVAL = 5  # seconds between delivery scans


# ─── HMAC Signing ──────────────────────────────────────────────────────────────

def sign_payload(payload: str, secret: str) -> str:
    """Create HMAC-SHA256 signature for a JSON payload string.

    Returns the signature in the format: sha256=<hex digest>
    """
    mac = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


# ─── Enqueue ───────────────────────────────────────────────────────────────────

def enqueue_status_change(conn, parcel_id: str, merchant_id: str, status: str, parcel_data: dict) -> int:
    """Create webhook_deliveries rows for all active subscriptions of a merchant.

    Returns the number of deliveries enqueued.
    """
    subs = conn.execute(
        sa.select(webhook_subscriptions).where(
            webhook_subscriptions.c.merchant_id == merchant_id,
            webhook_subscriptions.c.active == True,  # noqa: E712
        )
    ).mappings().all()

    count = 0
    for sub in subs:
        # Check if subscription listens to status_change events
        events = [e.strip() for e in sub["events"].split(",")]
        if "status_change" not in events:
            continue

        payload = json.dumps({
            "event": "status_change",
            "parcel_id": parcel_id,
            "status": status,
            "merchant_id": merchant_id,
            "data": parcel_data,
            "timestamp": utc_now_iso(),
        }, ensure_ascii=False)

        conn.execute(webhook_deliveries.insert().values(
            subscription_id=sub["id"],
            parcel_id=parcel_id,
            event="status_change",
            payload=payload,
            status="pending",
            attempts=0,
            max_attempts=MAX_ATTEMPTS,
            next_retry_at=None,  # ready immediately
            created_at=utc_now_iso(),
        ))
        count += 1

    return count


# ─── Delivery Logic ────────────────────────────────────────────────────────────

def _calculate_next_retry(attempt: int) -> str:
    """Calculate the next retry timestamp using exponential backoff.

    Backoff schedule: 10s, 30s, 90s, 270s, 810s
    """
    delay_seconds = BACKOFF_BASE * (BACKOFF_MULTIPLIER ** (attempt - 1))
    next_time = utc_now() + timedelta(seconds=delay_seconds)
    return next_time.replace(tzinfo=None).isoformat() + "Z"


def _deliver_one(delivery: dict, subscription: dict) -> None:
    """Attempt to deliver a single webhook. Updates the DB with result."""
    payload = delivery["payload"]
    signature = sign_payload(payload, subscription["secret"])

    headers = {
        "Content-Type": "application/json",
        "X-Tex-Signature": signature,
        "X-Tex-Delivery-Id": str(delivery["id"]),
    }

    attempt = delivery["attempts"] + 1

    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(subscription["url"], content=payload, headers=headers)

        if response.status_code < 300:
            # Success
            with engine.begin() as conn:
                conn.execute(
                    webhook_deliveries.update()
                    .where(webhook_deliveries.c.id == delivery["id"])
                    .values(
                        status="delivered",
                        attempts=attempt,
                        last_response_code=response.status_code,
                        last_error=None,
                        delivered_at=utc_now_iso(),
                    )
                )
            logger.info("Webhook %d delivered to %s (HTTP %d)",
                        delivery["id"], subscription["url"], response.status_code)
        else:
            # Non-success HTTP response — schedule retry or mark failed
            _handle_failure(delivery, attempt, f"HTTP {response.status_code}", response.status_code)

    except Exception as exc:
        _handle_failure(delivery, attempt, str(exc), None)


def _handle_failure(delivery: dict, attempt: int, error: str, response_code: int | None) -> None:
    """Mark delivery for retry or as permanently failed."""
    if attempt >= delivery["max_attempts"]:
        # Exhausted all retries
        with engine.begin() as conn:
            conn.execute(
                webhook_deliveries.update()
                .where(webhook_deliveries.c.id == delivery["id"])
                .values(
                    status="failed",
                    attempts=attempt,
                    last_response_code=response_code,
                    last_error=error,
                )
            )
        logger.warning("Webhook %d permanently failed after %d attempts: %s",
                       delivery["id"], attempt, error)
    else:
        # Schedule retry with exponential backoff
        next_retry = _calculate_next_retry(attempt)
        with engine.begin() as conn:
            conn.execute(
                webhook_deliveries.update()
                .where(webhook_deliveries.c.id == delivery["id"])
                .values(
                    attempts=attempt,
                    next_retry_at=next_retry,
                    last_response_code=response_code,
                    last_error=error,
                )
            )
        logger.info("Webhook %d attempt %d failed (%s), next retry at %s",
                    delivery["id"], attempt, error, next_retry)


# ─── Background Worker ─────────────────────────────────────────────────────────

def _poll_and_deliver() -> int:
    """Scan for pending deliveries ready to be sent. Returns count processed."""
    now_str = utc_now_iso()

    with engine.connect() as conn:
        # Find deliveries that are pending and ready (next_retry_at is NULL or <= now)
        rows = conn.execute(
            sa.select(webhook_deliveries).where(
                webhook_deliveries.c.status == "pending",
                sa.or_(
                    webhook_deliveries.c.next_retry_at == None,  # noqa: E711
                    webhook_deliveries.c.next_retry_at <= now_str,
                ),
            ).limit(50)  # batch size to avoid overwhelming
        ).mappings().all()

    processed = 0
    for delivery in rows:
        # Fetch the subscription for URL and secret
        with engine.connect() as conn:
            sub = conn.execute(
                sa.select(webhook_subscriptions).where(
                    webhook_subscriptions.c.id == delivery["subscription_id"]
                )
            ).mappings().first()

        if not sub or not sub["active"]:
            # Subscription deleted or deactivated — mark as failed
            with engine.begin() as conn:
                conn.execute(
                    webhook_deliveries.update()
                    .where(webhook_deliveries.c.id == delivery["id"])
                    .values(status="failed", last_error="subscription inactive or deleted")
                )
            continue

        _deliver_one(delivery, sub)
        processed += 1

    return processed


_worker_thread: threading.Thread | None = None
_worker_stop_event = threading.Event()


def start_worker() -> None:
    """Start the background webhook delivery worker thread."""
    global _worker_thread

    if _worker_thread is not None and _worker_thread.is_alive():
        return  # already running

    _worker_stop_event.clear()

    def _run():
        logger.info("Webhook delivery worker started (poll every %ds)", POLL_INTERVAL)
        while not _worker_stop_event.is_set():
            try:
                _poll_and_deliver()
            except Exception:
                logger.exception("Webhook worker error during poll cycle")
            _worker_stop_event.wait(timeout=POLL_INTERVAL)
        logger.info("Webhook delivery worker stopped")

    _worker_thread = threading.Thread(target=_run, daemon=True, name="webhook-worker")
    _worker_thread.start()


def stop_worker() -> None:
    """Signal the background worker to stop (used in tests/shutdown)."""
    _worker_stop_event.set()
    if _worker_thread is not None:
        _worker_thread.join(timeout=10)
