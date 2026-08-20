"""Integration + unit tests for the webhooks unit (Dev B — T6).

Covers:
  * Subscription CRUD (POST 201 create, POST 200 update, GET 200, GET 404)
  * Secret is never returned in any response
  * compute_signature format + known-vector + receiver compatibility
  * Dispatch on status update (mocked httpx) -> delivered
  * Retry with backoff exhausted (mocked httpx 500) -> failed after 5 attempts
  * Single-attempt state transitions (delivered / retrying / connection error)
  * Delivery-log query: filter by merchant / parcel, empty result, required param, field shape
  * update_status response shape unchanged (backward compatibility guard)

Network is never touched: httpx.AsyncClient is monkeypatched and the retry
backoff schedule is flattened to zero delays so tests run instantly.
"""
import asyncio
import hashlib
import hmac
import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import webhooks
from app.db import engine, webhook_deliveries, webhook_subscriptions
from app.main import app

client = TestClient(app)


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------
def _wipe_webhook_tables():
    with engine.begin() as conn:
        conn.execute(webhook_deliveries.delete())
        conn.execute(webhook_subscriptions.delete())


@pytest.fixture(autouse=True)
def _clean_webhook_tables():
    """Isolate every test AND leave no webhook rows behind.

    Cleaning afterwards matters: dispatch is wired into update_status via a
    BackgroundTask, and TestClient blocks until background tasks finish. A
    leftover active subscription would make the existing test_parcels.py status
    update fire a real webhook and retry against a dead URL for ~400s. Wiping
    after each test keeps the existing suite fast and green regardless of run
    order.
    """
    _wipe_webhook_tables()
    yield
    _wipe_webhook_tables()


@pytest.fixture
def no_backoff(monkeypatch):
    """Flatten the retry backoff so retry loops don't actually sleep."""
    monkeypatch.setattr(webhooks, "BACKOFF_SCHEDULE", [0, 0, 0, 0, 0])


class _Resp:
    def __init__(self, status_code):
        self.status_code = status_code


class _Recorder:
    def __init__(self):
        self.calls = []


def _client_factory(recorder, status_code=200, exc=None):
    """Build a fake httpx.AsyncClient class that records POSTs."""

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, content=None, headers=None):
            recorder.calls.append({"url": url, "content": content, "headers": headers})
            if exc is not None:
                raise exc
            return _Resp(status_code)

    return _FakeAsyncClient


def _patch_httpx(monkeypatch, recorder, status_code=200, exc=None):
    monkeypatch.setattr(
        webhooks.httpx, "AsyncClient", _client_factory(recorder, status_code, exc)
    )


def _create_parcel(merchant_id="M-100"):
    return client.post(
        "/parcels",
        json={
            "merchant_id": merchant_id,
            "recipient_name": "Test User",
            "recipient_phone": "0812345678",
            "address": "1 Test Rd",
            "district": "Bang Rak",
            "cod_amount": 150.0,
        },
    ).json()


def _register(merchant_id="M-100", callback_url="http://localhost:9410/hook", secret="whsec_test"):
    return client.post(
        "/webhooks/subscriptions",
        json={"merchant_id": merchant_id, "callback_url": callback_url, "secret": secret},
    )


def _deliveries(merchant_id, parcel_id=None):
    params = {"merchant_id": merchant_id}
    if parcel_id is not None:
        params["parcel_id"] = parcel_id
    return client.get("/webhooks/deliveries", params=params)


def _insert_subscription(merchant_id="M-100", callback_url="http://localhost:9410/hook", secret="whsec_test"):
    ts = "2026-09-15T02:00:00Z"
    with engine.begin() as conn:
        conn.execute(
            webhook_subscriptions.insert().values(
                merchant_id=merchant_id,
                callback_url=callback_url,
                secret=secret,
                active=True,
                created_at=ts,
                updated_at=ts,
            )
        )


def _insert_delivery(merchant_id="M-100", parcel_id="TEX-2026-000001", status="DELIVERED",
                     payload='{"event_id":"e","merchant_id":"M-100"}', state="pending", attempts=0):
    event_id = str(uuid.uuid4())
    ts = "2026-09-15T02:00:00Z"
    with engine.begin() as conn:
        res = conn.execute(
            webhook_deliveries.insert().values(
                event_id=event_id,
                merchant_id=merchant_id,
                parcel_id=parcel_id,
                status=status,
                payload=payload,
                state=state,
                attempts=attempts,
                max_attempts=5,
                next_attempt_at=ts,
                created_at=ts,
            )
        )
        delivery_id = res.inserted_primary_key[0]
    return delivery_id, event_id


def _delivery_by_id(delivery_id):
    with engine.connect() as conn:
        return conn.execute(
            sa.select(webhook_deliveries).where(webhook_deliveries.c.id == delivery_id)
        ).mappings().first()


# ---------------------------------------------------------------------------
# compute_signature
# ---------------------------------------------------------------------------
def test_compute_signature_format():
    sig = webhooks.compute_signature(b'{"a":1}', "secret")
    assert sig.startswith("sha256=")
    hexpart = sig.split("=", 1)[1]
    assert len(hexpart) == 64
    int(hexpart, 16)  # must be valid hex


def test_compute_signature_known_vector():
    payload = b'{"event_id":"e1","merchant_id":"M-100"}'
    secret = "whsec_test"
    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    assert webhooks.compute_signature(payload, secret) == expected


def test_compute_signature_matches_receiver_expectation():
    # webhook_receiver.py strips the "sha256=" prefix and compares the raw hex
    # against hmac(secret, raw_body). Verify our hex matches that computation.
    payload = b'{"parcel_id":"TEX-2026-000001","status":"DELIVERED"}'
    secret = "whsec_m100_7d3f9a"
    sig = webhooks.compute_signature(payload, secret)
    got_hex = sig.split("=", 1)[1]
    expected_hex = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(got_hex, expected_hex)


# ---------------------------------------------------------------------------
# Subscription CRUD
# ---------------------------------------------------------------------------
def test_create_subscription_returns_201_without_secret():
    r = _register("M-100", "http://localhost:9410/hook", "whsec_m100")
    assert r.status_code == 201
    body = r.json()
    assert body["merchant_id"] == "M-100"
    assert body["callback_url"] == "http://localhost:9410/hook"
    assert body["active"] is True
    assert "created_at" in body
    assert "secret" not in body


def test_reregister_subscription_returns_200_without_secret():
    _register("M-100", "http://localhost:9410/hook", "whsec_old")
    r = _register("M-100", "http://localhost:9999/new", "whsec_new")
    assert r.status_code == 200
    body = r.json()
    assert body["merchant_id"] == "M-100"
    assert body["callback_url"] == "http://localhost:9999/new"
    assert "updated_at" in body
    assert "secret" not in body


def test_get_subscription_returns_200_without_secret():
    _register("M-113", "http://localhost:9411/hook", "whsec_m113")
    r = client.get("/webhooks/subscriptions/M-113")
    assert r.status_code == 200
    body = r.json()
    assert body["merchant_id"] == "M-113"
    assert body["callback_url"] == "http://localhost:9411/hook"
    assert body["active"] is True
    assert "secret" not in body


def test_get_unknown_subscription_returns_404():
    r = client.get("/webhooks/subscriptions/M-DOES-NOT-EXIST")
    assert r.status_code == 404
    assert r.json()["detail"] == "subscription not found"


# ---------------------------------------------------------------------------
# Dispatch via status update (end-to-end through update_status)
# ---------------------------------------------------------------------------
def test_status_update_dispatches_and_delivers(monkeypatch, no_backoff):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=200)
    _register("M-100", "http://localhost:9410/hook", "whsec_test")
    p = _create_parcel("M-100")

    client.put(f"/parcels/{p['id']}/status", json={"status": "DELIVERED", "rider_id": "R-001"})

    rows = _deliveries("M-100").json()
    assert len(rows) == 1
    d = rows[0]
    assert d["parcel_id"] == p["id"]
    assert d["status"] == "DELIVERED"
    assert d["state"] == "delivered"
    assert d["attempts"] == 1
    assert d["last_http_status"] == 200
    assert d["delivered_at"] is not None

    # exactly one POST, carrying a correct signature over the exact body sent
    assert len(rec.calls) == 1
    sent = rec.calls[0]
    assert sent["url"] == "http://localhost:9410/hook"
    assert sent["headers"]["X-Tex-Signature"] == webhooks.compute_signature(sent["content"], "whsec_test")


def test_status_update_without_subscription_creates_no_delivery(monkeypatch, no_backoff):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=200)
    p = _create_parcel("M-999")  # no subscription registered for M-999

    client.put(f"/parcels/{p['id']}/status", json={"status": "DELIVERED"})

    assert _deliveries("M-999").json() == []
    assert rec.calls == []


def test_status_update_retries_then_fails(monkeypatch, no_backoff):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=500)
    _register("M-100", "http://localhost:9410/hook", "whsec_test")
    p = _create_parcel("M-100")

    client.put(f"/parcels/{p['id']}/status", json={"status": "DELIVERED"})

    rows = _deliveries("M-100").json()
    assert len(rows) == 1
    d = rows[0]
    assert d["state"] == "failed"
    assert d["attempts"] == 5
    assert d["last_http_status"] == 500
    assert d["failed_at"] is not None
    assert len(rec.calls) == 5  # 5 delivery attempts made


# ---------------------------------------------------------------------------
# Single-attempt state transitions (unit level on _attempt_delivery)
# ---------------------------------------------------------------------------
def test_attempt_delivery_success_marks_delivered(monkeypatch):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=200)
    _insert_subscription("M-100", secret="whsec_test")
    delivery_id, _ = _insert_delivery("M-100", "TEX-2026-000001")

    ok = asyncio.run(webhooks._attempt_delivery(delivery_id, 1))

    assert ok is True
    d = _delivery_by_id(delivery_id)
    assert d["state"] == "delivered"
    assert d["attempts"] == 1
    assert d["last_http_status"] == 200
    assert d["delivered_at"] is not None
    assert d["next_attempt_at"] is None


def test_attempt_delivery_non_2xx_marks_retrying(monkeypatch, no_backoff):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=503)
    _insert_subscription("M-100", secret="whsec_test")
    delivery_id, _ = _insert_delivery("M-100", "TEX-2026-000001")

    ok = asyncio.run(webhooks._attempt_delivery(delivery_id, 1))

    assert ok is False
    d = _delivery_by_id(delivery_id)
    assert d["state"] == "retrying"
    assert d["last_http_status"] == 503
    assert d["last_error"] == "HTTP 503"
    assert d["next_attempt_at"] is not None


def test_attempt_delivery_connection_error_marks_retrying(monkeypatch, no_backoff):
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, exc=RuntimeError("connection refused"))
    _insert_subscription("M-100", secret="whsec_test")
    delivery_id, _ = _insert_delivery("M-100", "TEX-2026-000001")

    ok = asyncio.run(webhooks._attempt_delivery(delivery_id, 1))

    assert ok is False
    d = _delivery_by_id(delivery_id)
    assert d["state"] == "retrying"
    assert d["last_http_status"] is None
    assert d["last_error"] is not None
    assert d["next_attempt_at"] is not None


# ---------------------------------------------------------------------------
# Delivery log query (T5 endpoint)
# ---------------------------------------------------------------------------
def test_delivery_log_filters_by_merchant_and_parcel():
    _insert_subscription("M-100")
    _insert_delivery("M-100", "TEX-2026-000001")
    _insert_delivery("M-100", "TEX-2026-000002")
    _insert_delivery("M-113", "TEX-2026-000003")

    all_m100 = _deliveries("M-100").json()
    assert len(all_m100) == 2
    assert {r["parcel_id"] for r in all_m100} == {"TEX-2026-000001", "TEX-2026-000002"}

    one = _deliveries("M-100", "TEX-2026-000001").json()
    assert len(one) == 1
    assert one[0]["parcel_id"] == "TEX-2026-000001"


def test_delivery_log_empty_for_unknown_merchant():
    assert _deliveries("M-UNKNOWN").json() == []


def test_delivery_log_requires_merchant_id():
    r = client.get("/webhooks/deliveries")
    assert r.status_code == 422  # missing required query parameter


def test_delivery_log_row_has_expected_fields():
    _insert_subscription("M-100")
    _insert_delivery("M-100", "TEX-2026-000001")
    row = _deliveries("M-100").json()[0]
    for field in (
        "event_id", "parcel_id", "merchant_id", "status", "state",
        "attempts", "last_http_status", "created_at", "delivered_at", "failed_at",
    ):
        assert field in row


# ---------------------------------------------------------------------------
# Backward compatibility guard (T7)
# ---------------------------------------------------------------------------
def test_update_status_response_shape_unchanged(monkeypatch, no_backoff):
    # Webhook dispatch is a side effect; it must not alter the existing response.
    rec = _Recorder()
    _patch_httpx(monkeypatch, rec, status_code=200)
    _register("M-100", "http://localhost:9410/hook", "whsec_test")
    p = _create_parcel("M-100")

    r = client.put(f"/parcels/{p['id']}/status", json={"status": "OUT_FOR_DELIVERY"})

    assert r.status_code == 200
    assert r.json() == {"id": p["id"], "status": "OUT_FOR_DELIVERY"}
