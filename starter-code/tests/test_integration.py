"""Automated integration tests for CR-2026-081.

Covers:
- Dev A: Webhook subscription CRUD, HMAC signing, dispatch on status update
- Dev B: Delivery log endpoint, backward compatibility
- Dev C: COD summary + settle (will pass once Dev C merges)
- Dev D: Finance page serving + static files

Run:  python -m pytest tests/test_integration.py -v
"""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


# ═══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _create_parcel(merchant_id="M-100", cod_amount=150.0):
    """Create a parcel and return its response JSON."""
    return client.post("/parcels", json={
        "merchant_id": merchant_id,
        "recipient_name": "Integration Test",
        "recipient_phone": "0899999999",
        "address": "99 Test Road",
        "district": "Chatuchak",
        "cod_amount": cod_amount,
    }).json()


def _register_subscription(merchant_id="M-100", secret="test_secret_123"):
    """Register a webhook subscription."""
    return client.post("/webhooks/subscriptions", json={
        "merchant_id": merchant_id,
        "callback_url": "http://localhost:9999/hook",
        "secret": secret,
    })


def _compute_expected_signature(payload_bytes: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 signature the same way the system does."""
    sig = hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={sig}"


# ═══════════════════════════════════════════════════════════════════════════════
# DEV A — WEBHOOK SUBSCRIPTION CRUD
# ═══════════════════════════════════════════════════════════════════════════════

class TestWebhookSubscriptions:
    """Subscription registration and retrieval."""

    def test_create_subscription_returns_201(self):
        r = client.post("/webhooks/subscriptions", json={
            "merchant_id": "M-TEST-201",
            "callback_url": "http://example.com/hook",
            "secret": "s3cret",
        })
        assert r.status_code == 201
        data = r.json()
        assert data["merchant_id"] == "M-TEST-201"
        assert data["callback_url"] == "http://example.com/hook"
        assert data["active"] is True

    def test_update_subscription_returns_200(self):
        # First create
        client.post("/webhooks/subscriptions", json={
            "merchant_id": "M-TEST-200",
            "callback_url": "http://old.com/hook",
            "secret": "old_secret",
        })
        # Then update
        r = client.post("/webhooks/subscriptions", json={
            "merchant_id": "M-TEST-200",
            "callback_url": "http://new.com/hook",
            "secret": "new_secret",
        })
        assert r.status_code == 200
        assert r.json()["callback_url"] == "http://new.com/hook"

    def test_get_subscription_200(self):
        _register_subscription("M-TEST-GET", "secret_get")
        r = client.get("/webhooks/subscriptions/M-TEST-GET")
        assert r.status_code == 200
        data = r.json()
        assert data["merchant_id"] == "M-TEST-GET"
        assert data["active"] is True
        # Secret must NOT be returned
        assert "secret" not in data

    def test_get_subscription_404(self):
        r = client.get("/webhooks/subscriptions/M-NONEXISTENT")
        assert r.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════════
# DEV A — HMAC SIGNATURE
# ═══════════════════════════════════════════════════════════════════════════════

class TestHmacSignature:
    """Verify HMAC-SHA256 signature computation."""

    def test_compute_signature_known_value(self):
        """Known input -> known output to verify correctness."""
        from app.webhooks import compute_signature

        payload = b'{"event_id":"abc","parcel_id":"TEX-2026-000001","status":"DELIVERED"}'
        secret = "whsec_m100_7d3f9a"
        result = compute_signature(payload, secret)

        # Verify format
        assert result.startswith("sha256=")

        # Verify against our own computation
        expected = _compute_expected_signature(payload, secret)
        assert result == expected

    def test_signature_changes_with_different_secret(self):
        from app.webhooks import compute_signature

        payload = b'{"test": true}'
        sig1 = compute_signature(payload, "secret_a")
        sig2 = compute_signature(payload, "secret_b")
        assert sig1 != sig2

    def test_signature_changes_with_different_payload(self):
        from app.webhooks import compute_signature

        secret = "same_secret"
        sig1 = compute_signature(b'{"a":1}', secret)
        sig2 = compute_signature(b'{"a":2}', secret)
        assert sig1 != sig2


# ═══════════════════════════════════════════════════════════════════════════════
# DEV A — DISPATCH ON STATUS UPDATE
# ═══════════════════════════════════════════════════════════════════════════════

class TestWebhookDispatch:
    """Webhook dispatch triggers on parcel status update."""

    def test_status_update_triggers_dispatch(self):
        """When a parcel status changes, dispatch_webhook is called."""
        _register_subscription("M-DISPATCH", "dispatch_secret")
        parcel = _create_parcel("M-DISPATCH")

        with patch("app.main.dispatch_webhook") as mock_dispatch:
            r = client.put(f"/parcels/{parcel['id']}/status", json={
                "status": "DELIVERED",
                "rider_id": "R-005",
            })
            assert r.status_code == 200
            assert r.json() == {"id": parcel["id"], "status": "DELIVERED"}
            mock_dispatch.assert_called_once_with(parcel["id"], "DELIVERED", "M-DISPATCH")

    def test_status_update_response_shape_unchanged(self):
        """Response must be exactly {id, status} — backward compat."""
        parcel = _create_parcel()
        with patch("app.webhooks._attempt_with_retries", new_callable=AsyncMock):
            r = client.put(f"/parcels/{parcel['id']}/status", json={
                "status": "OUT_FOR_DELIVERY",
                "rider_id": "R-009",
            })
        data = r.json()
        assert set(data.keys()) == {"id", "status"}
        assert data["id"] == parcel["id"]
        assert data["status"] == "OUT_FOR_DELIVERY"


# ═══════════════════════════════════════════════════════════════════════════════
# DEV B — DELIVERY LOG
# ═══════════════════════════════════════════════════════════════════════════════

class TestDeliveryLog:
    """Delivery log query endpoint."""

    def test_delivery_log_returns_list(self):
        r = client.get("/webhooks/deliveries?merchant_id=M-100")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_delivery_log_requires_merchant_id(self):
        r = client.get("/webhooks/deliveries")
        assert r.status_code == 422  # missing required param

    def test_delivery_log_with_parcel_filter(self):
        r = client.get("/webhooks/deliveries?merchant_id=M-100&parcel_id=TEX-2026-000001")
        assert r.status_code == 200
        assert isinstance(r.json(), list)


# ═══════════════════════════════════════════════════════════════════════════════
# DEV B — BACKWARD COMPATIBILITY
# ═══════════════════════════════════════════════════════════════════════════════

class TestBackwardCompat:
    """Original API behavior must not break."""

    def test_create_parcel_still_works(self):
        r = client.post("/parcels", json={
            "merchant_id": "M-113",
            "recipient_name": "Compat Test",
            "recipient_phone": "0811111111",
            "address": "1 Old Rd",
            "district": "Bang Rak",
            "cod_amount": 200.0,
        })
        assert r.status_code == 201
        assert "id" in r.json()
        assert r.json()["status"] == "CREATED"

    def test_get_parcel_still_returns_history(self):
        p = _create_parcel()
        r = client.get(f"/parcels/{p['id']}")
        assert r.status_code == 200
        data = r.json()
        assert "history" in data
        assert data["history"][0]["status"] == "CREATED"

    def test_unknown_parcel_still_404(self):
        assert client.get("/parcels/TEX-FAKE-999999").status_code == 404

    def test_cod_record_still_works(self):
        p = _create_parcel(cod_amount=500.0)
        r = client.post(f"/parcels/{p['id']}/cod", json={
            "rider_id": "R-031",
            "amount": 500.0,
        })
        assert r.status_code == 201
        assert r.json() == {"ok": True}


# ═══════════════════════════════════════════════════════════════════════════════
# DEV D — FINANCE PAGE
# ═══════════════════════════════════════════════════════════════════════════════

class TestFinancePage:
    """Finance screen serving and static files."""

    def test_finance_page_serves_html(self):
        r = client.get("/finance")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        assert "COD Reconciliation" in r.text

    def test_finance_page_links_css(self):
        assert "/static/finance.css" in client.get("/finance").text

    def test_finance_page_links_js(self):
        assert "/static/finance.js" in client.get("/finance").text

    def test_static_css_served(self):
        r = client.get("/static/finance.css")
        assert r.status_code == 200
        assert "text/css" in r.headers["content-type"]
        assert ".flagged" in r.text  # flagged row styling exists

    def test_static_js_served(self):
        r = client.get("/static/finance.js")
        assert r.status_code == 200
        assert "application/javascript" in r.headers["content-type"] or \
               "text/javascript" in r.headers["content-type"]
        assert "/cod/summary" in r.text  # calls the right endpoint
        assert "/cod/settle" in r.text   # calls settle endpoint

    def test_no_external_cdn_references(self):
        """No CDN links allowed — must work offline."""
        html = client.get("/finance").text
        css = client.get("/static/finance.css").text
        js = client.get("/static/finance.js").text
        all_content = html + css + js
        # Should not reference any external CDN
        assert "cdn." not in all_content.lower()
        assert "googleapis.com" not in all_content
        assert "cloudflare" not in all_content.lower()
        assert "unpkg.com" not in all_content

    def test_page_has_date_picker(self):
        html = client.get("/finance").text
        assert 'type="date"' in html

    def test_page_has_table_headers(self):
        html = client.get("/finance").text
        assert "Rider" in html
        assert "Parcels" in html
        assert "Expected" in html
        assert "Variance" in html
        assert "Flagged" in html
        assert "Settled" in html


# ═══════════════════════════════════════════════════════════════════════════════
# DEV C — COD SUMMARY + SETTLE (will pass after Dev C merges)
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.skip(reason="Waiting for Dev C to merge app/cod.py")
class TestCodSummary:
    """COD reconciliation endpoints.

    These tests require:
    1. Dev C's code merged (app/cod.py with GET /cod/summary and POST /cod/settle)
    2. Data seeded: python seed_cod.py ../sample-cod-day.csv
    """

    def test_cod_summary_endpoint_exists(self):
        """GET /cod/summary should respond (not 404/405)."""
        r = client.get("/cod/summary?date=2026-09-15")
        assert r.status_code != 404, "GET /cod/summary not implemented yet (waiting for Dev C)"
        assert r.status_code != 405

    def test_cod_summary_date_2026_09_15(self):
        """Must match expected-cod-summary.csv for 5 riders."""
        r = client.get("/cod/summary?date=2026-09-15")
        assert r.status_code == 200
        data = r.json()
        assert len(data) == 5, f"Expected 5 riders, got {len(data)}"

        # Verify each rider matches expected
        by_rider = {row["rider_id"]: row for row in data}

        assert by_rider["R-005"]["parcels"] == 8
        assert by_rider["R-005"]["expected_thb"] == 6090
        assert by_rider["R-005"]["variance_thb"] == 0
        assert by_rider["R-005"]["flagged"] is False

        assert by_rider["R-009"]["parcels"] == 6
        assert by_rider["R-009"]["expected_thb"] == 3254

        assert by_rider["R-017"]["parcels"] == 5
        assert by_rider["R-017"]["expected_thb"] == 1829
        assert by_rider["R-017"]["variance_thb"] == -120
        assert by_rider["R-017"]["flagged"] is True

        assert by_rider["R-023"]["parcels"] == 4
        assert by_rider["R-023"]["expected_thb"] == 2855
        assert by_rider["R-023"]["variance_thb"] == -1200
        assert by_rider["R-023"]["flagged"] is True

        assert by_rider["R-031"]["parcels"] == 5
        assert by_rider["R-031"]["expected_thb"] == 3260
        assert by_rider["R-031"]["variance_thb"] == 0

    def test_cod_summary_date_2026_09_16_proves_cutoff(self):
        """Must return exactly 3 riders (proves 20:00 BKK cutoff)."""
        r = client.get("/cod/summary?date=2026-09-16")
        assert r.status_code == 200
        data = r.json()
        assert len(data) == 3, f"Expected 3 riders for 2026-09-16, got {len(data)}"

        by_rider = {row["rider_id"]: row for row in data}
        assert "R-017" in by_rider
        assert "R-023" in by_rider
        assert "R-031" in by_rider

        assert by_rider["R-017"]["expected_thb"] == 199
        assert by_rider["R-023"]["expected_thb"] == 640
        assert by_rider["R-031"]["expected_thb"] == 875

    def test_cod_settle_marks_rider(self):
        """POST /cod/settle marks a rider as settled."""
        r = client.post("/cod/settle", json={
            "rider_id": "R-005",
            "date": "2026-09-15",
        })
        assert r.status_code == 200

        # Verify settled appears in summary
        r = client.get("/cod/summary?date=2026-09-15")
        data = r.json()
        by_rider = {row["rider_id"]: row for row in data}
        assert by_rider["R-005"]["settled"] is True

    def test_cod_settle_idempotent(self):
        """Settling same rider+date twice should not error."""
        body = {"rider_id": "R-009", "date": "2026-09-15"}
        r1 = client.post("/cod/settle", json=body)
        r2 = client.post("/cod/settle", json=body)
        assert r1.status_code == 200
        assert r2.status_code == 200
