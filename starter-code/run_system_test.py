#!/usr/bin/env python3
"""Automated full system test for ParcelTrack CR-2026-081.

Run: python run_system_test.py
(from starter-code/ directory)

This script:
1. Resets the database
2. Seeds all test data
3. Runs pytest (unit + integration tests)
4. Runs end-to-end acceptance tests against all endpoints
5. Verifies COD summary against expected-cod-summary.csv
6. Tests webhook subscription + dispatch flow
7. Tests finance page serving
8. Prints a full report

Exit code 0 = all pass, 1 = failures detected.
"""
import csv
import os
import subprocess
import sys

# Ensure we can import app modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS = "✓"
FAIL = "✗"
results = []


def check(name, condition, detail=""):
    status = PASS if condition else FAIL
    results.append((status, name, detail))
    return condition


def section(title):
    print(f"\n{'─' * 60}")
    print(f"  {title}")
    print(f"{'─' * 60}")


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    # ══════════════════════════════════════════════════════════════
    section("1. RESET DATABASE & SEED DATA")
    # ══════════════════════════════════════════════════════════════

    # Remove old DB
    if os.path.exists("parceltrack.db"):
        os.remove("parceltrack.db")
    print("  Database reset.")

    # Seed original test data
    r = subprocess.run([sys.executable, "seed_cod.py", "../sample-cod-day.csv"],
                       capture_output=True, text=True)
    check("Seed sample-cod-day.csv", r.returncode == 0, r.stdout.strip().split('\n')[0] if r.stdout else r.stderr)

    # Seed demo data
    r = subprocess.run([sys.executable, "seed_demo.py"], capture_output=True, text=True)
    check("Seed demo data (Aug 18-20)", r.returncode == 0, r.stdout.strip().split('\n')[0] if r.stdout else r.stderr)

    # Seed bulk data
    r = subprocess.run([sys.executable, "seed_bulk.py"], capture_output=True, text=True)
    check("Seed bulk data (Aug 10-20)", r.returncode == 0, r.stdout.strip().split('\n')[0] if r.stdout else r.stderr)

    # ══════════════════════════════════════════════════════════════
    section("2. PYTEST (50 unit + integration tests)")
    # ══════════════════════════════════════════════════════════════

    r = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q", "--tb=line"],
                       capture_output=True, text=True)
    passed = "passed" in r.stdout and "failed" not in r.stdout
    # Extract summary line
    for line in r.stdout.strip().split('\n'):
        if "passed" in line:
            check("pytest", passed, line.strip())
            break
    else:
        check("pytest", passed, r.stdout[-200:] if r.stdout else r.stderr[-200:])

    # ══════════════════════════════════════════════════════════════
    section("3. ACCEPTANCE TESTS — Parcel API (original)")
    # ══════════════════════════════════════════════════════════════

    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)

    # Create parcel
    r = client.post("/parcels", json={
        "merchant_id": "M-100", "recipient_name": "System Test",
        "recipient_phone": "0899999999", "address": "1 Test Rd",
        "district": "Bang Rak", "cod_amount": 750.0,
    })
    check("POST /parcels → 201", r.status_code == 201, f"id={r.json().get('id')}")
    pid = r.json()["id"]

    # Get parcel
    r = client.get(f"/parcels/{pid}")
    check("GET /parcels/{id} → 200", r.status_code == 200)
    check("  parcel has history", len(r.json().get("history", [])) == 1)

    # Update status
    r = client.put(f"/parcels/{pid}/status", json={"status": "DELIVERED", "rider_id": "R-005"})
    check("PUT /parcels/{id}/status → 200", r.status_code == 200)
    check("  response shape = {id, status}", set(r.json().keys()) == {"id", "status"})

    # Record COD
    r = client.post(f"/parcels/{pid}/cod", json={"rider_id": "R-005", "amount": 750.0})
    check("POST /parcels/{id}/cod → 201", r.status_code == 201)

    # Get rider parcels
    r = client.get("/riders/R-005/parcels")
    check("GET /riders/{id}/parcels → 200", r.status_code == 200)

    # 404 for unknown
    r = client.get("/parcels/TEX-FAKE-999999")
    check("GET unknown parcel → 404", r.status_code == 404)

    # ══════════════════════════════════════════════════════════════
    section("4. ACCEPTANCE TESTS — Webhooks")
    # ══════════════════════════════════════════════════════════════

    # Register subscription
    r = client.post("/webhooks/subscriptions", json={
        "merchant_id": "M-100",
        "callback_url": "http://localhost:9410/webhooks/parceltrack",
        "secret": "whsec_m100_7d3f9a",
    })
    check("POST /webhooks/subscriptions → 201", r.status_code == 201)

    # Update existing (upsert)
    r = client.post("/webhooks/subscriptions", json={
        "merchant_id": "M-100",
        "callback_url": "http://localhost:9410/webhooks/parceltrack",
        "secret": "whsec_m100_7d3f9a",
    })
    check("POST /webhooks/subscriptions (update) → 200", r.status_code == 200)

    # Get subscription
    r = client.get("/webhooks/subscriptions/M-100")
    check("GET /webhooks/subscriptions/M-100 → 200", r.status_code == 200)
    check("  secret NOT in response", "secret" not in r.json())

    # 404 for unknown merchant
    r = client.get("/webhooks/subscriptions/M-NONE")
    check("GET unknown subscription → 404", r.status_code == 404)

    # Delivery log
    r = client.get("/webhooks/deliveries?merchant_id=M-100")
    check("GET /webhooks/deliveries → 200", r.status_code == 200)
    check("  returns list", isinstance(r.json(), list))

    # Missing param
    r = client.get("/webhooks/deliveries")
    check("GET /webhooks/deliveries (no param) → 422", r.status_code == 422)

    # HMAC signature
    from app.webhooks import compute_signature
    import hashlib, hmac
    payload = b'{"event_id":"test","parcel_id":"TEX-2026-000001","status":"DELIVERED"}'
    sig = compute_signature(payload, "whsec_m100_7d3f9a")
    expected_hex = hmac.new(b"whsec_m100_7d3f9a", payload, hashlib.sha256).hexdigest()
    check("HMAC signature correct", sig == f"sha256={expected_hex}")

    # ══════════════════════════════════════════════════════════════
    section("5. ACCEPTANCE TESTS — COD Reconciliation")
    # ══════════════════════════════════════════════════════════════

    # Date 2026-09-15 (from sample-cod-day.csv)
    r = client.get("/cod/summary?date=2026-09-15")
    check("GET /cod/summary?date=2026-09-15 → 200", r.status_code == 200)
    data = r.json()
    check("  returns 5 riders", len(data) == 5, f"got {len(data)}")

    # Verify against expected-cod-summary.csv
    expected_path = os.path.join(os.pardir, "expected-cod-summary.csv")
    with open(expected_path, encoding="utf-8") as f:
        expected_rows = list(csv.DictReader(f))

    expected_sep15 = [r for r in expected_rows if r["settlementDate"] == "2026-09-15"]
    by_rider = {row["rider_id"]: row for row in data}

    all_match = True
    for exp in expected_sep15:
        rid = exp["riderId"]
        if rid not in by_rider:
            all_match = False
            continue
        actual = by_rider[rid]
        if actual["parcels"] != int(exp["parcels"]):
            all_match = False
        if actual["expected_thb"] != int(exp["expectedTHB"]):
            all_match = False
        if actual["variance_thb"] != int(exp["varianceTHB"]):
            all_match = False
        exp_flagged = exp["flagged"] == "YES"
        if actual["flagged"] != exp_flagged:
            all_match = False

    check("  matches expected-cod-summary.csv exactly", all_match)

    # Date 2026-09-16 (cutoff proof)
    r = client.get("/cod/summary?date=2026-09-16")
    data16 = r.json()
    check("GET /cod/summary?date=2026-09-16 → 3 riders (cutoff)", len(data16) == 3, f"got {len(data16)}")

    # Verify specific values for Sep 16
    expected_sep16 = [r for r in expected_rows if r["settlementDate"] == "2026-09-16"]
    by_rider16 = {row["rider_id"]: row for row in data16}
    sep16_match = True
    for exp in expected_sep16:
        rid = exp["riderId"]
        if rid not in by_rider16:
            sep16_match = False
            continue
        if by_rider16[rid]["expected_thb"] != int(exp["expectedTHB"]):
            sep16_match = False
    check("  Sep 16 values match expected", sep16_match)

    # Settle
    r = client.post("/cod/settle", json={"rider_id": "R-005", "date": "2026-09-15"})
    check("POST /cod/settle → 200", r.status_code == 200)

    # Idempotent
    r = client.post("/cod/settle", json={"rider_id": "R-005", "date": "2026-09-15"})
    check("POST /cod/settle (idempotent) → 200", r.status_code == 200)

    # Verify settled in summary
    r = client.get("/cod/summary?date=2026-09-15")
    by_rider = {row["rider_id"]: row for row in r.json()}
    check("  R-005 shows settled=true", by_rider["R-005"]["settled"] is True)
    check("  R-031 shows settled=false", by_rider["R-031"]["settled"] is False)

    # Flagged riders
    flagged = [row for row in r.json() if row["flagged"]]
    check("  Flagged riders: R-017, R-023", set(r["rider_id"] for r in flagged) == {"R-017", "R-023"})

    # Demo data (Aug 18)
    r = client.get("/cod/summary?date=2026-08-18")
    check("GET /cod/summary?date=2026-08-18 (demo)", r.status_code == 200 and len(r.json()) >= 5)

    # Bulk data (Aug 15)
    r = client.get("/cod/summary?date=2026-08-15")
    check("GET /cod/summary?date=2026-08-15 (bulk)", r.status_code == 200 and len(r.json()) >= 5)

    # ══════════════════════════════════════════════════════════════
    section("6. ACCEPTANCE TESTS — Finance Page")
    # ══════════════════════════════════════════════════════════════

    r = client.get("/finance")
    check("GET /finance → 200 HTML", r.status_code == 200 and "text/html" in r.headers["content-type"])
    html = r.text
    check("  contains 'COD Reconciliation'", "COD Reconciliation" in html)
    check("  has date picker", 'type="date"' in html)
    check("  links to finance.css", "/static/finance.css" in html)
    check("  links to finance.js", "/static/finance.js" in html)

    r = client.get("/static/finance.css")
    css = r.text
    check("GET /static/finance.css → 200", r.status_code == 200)
    check("  has .flagged style", ".flagged" in css)
    check("  has print styles", "@media print" in css)

    r = client.get("/static/finance.js")
    js = r.text
    check("GET /static/finance.js → 200", r.status_code == 200)
    check("  calls /cod/summary", "/cod/summary" in js)
    check("  calls /cod/settle", "/cod/settle" in js)

    # No CDN
    all_content = html + css + js
    check("  NO external CDN references", all(
        x not in all_content.lower()
        for x in ["cdn.", "googleapis.com", "cloudflare", "unpkg.com"]
    ))

    # ══════════════════════════════════════════════════════════════
    section("7. REPORT")
    # ══════════════════════════════════════════════════════════════

    print()
    passed_count = sum(1 for s, _, _ in results if s == PASS)
    failed_count = sum(1 for s, _, _ in results if s == FAIL)
    total = len(results)

    for status, name, detail in results:
        detail_str = f"  ({detail})" if detail else ""
        print(f"  {status} {name}{detail_str}")

    print()
    print(f"{'═' * 60}")
    if failed_count == 0:
        print(f"  ALL {total} CHECKS PASSED ✓")
    else:
        print(f"  {passed_count}/{total} PASSED, {failed_count} FAILED ✗")
        print()
        print("  FAILURES:")
        for status, name, detail in results:
            if status == FAIL:
                print(f"    {FAIL} {name} — {detail}")
    print(f"{'═' * 60}")

    sys.exit(0 if failed_count == 0 else 1)


if __name__ == "__main__":
    main()
