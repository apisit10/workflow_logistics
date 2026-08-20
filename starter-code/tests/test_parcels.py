from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _create():
    return client.post("/parcels", json={
        "merchant_id": "M-100", "recipient_name": "Test User", "recipient_phone": "0812345678",
        "address": "1 Test Rd", "district": "Bang Rak", "cod_amount": 150.0,
    }).json()


def test_create_and_get_parcel():
    p = _create()
    assert p["status"] == "CREATED"
    got = client.get(f"/parcels/{p['id']}").json()
    assert got["merchant_id"] == "M-100"
    assert got["history"][0]["status"] == "CREATED"


def test_status_update_appends_history():
    p = _create()
    # Valid transition: CREATED -> PICKED_UP
    client.put(f"/parcels/{p['id']}/status", json={"status": "PICKED_UP", "rider_id": "R-001"})
    got = client.get(f"/parcels/{p['id']}").json()
    assert got["status"] == "PICKED_UP"
    assert len(got["history"]) == 2


def test_full_delivery_flow():
    """Test the full happy-path: CREATED -> PICKED_UP -> OUT_FOR_DELIVERY -> DELIVERED."""
    p = _create()
    r = client.put(f"/parcels/{p['id']}/status", json={"status": "PICKED_UP", "rider_id": "R-001"})
    assert r.status_code == 200
    r = client.put(f"/parcels/{p['id']}/status", json={"status": "OUT_FOR_DELIVERY"})
    assert r.status_code == 200
    r = client.put(f"/parcels/{p['id']}/status", json={"status": "DELIVERED"})
    assert r.status_code == 200
    got = client.get(f"/parcels/{p['id']}").json()
    assert got["status"] == "DELIVERED"
    assert len(got["history"]) == 4


def test_invalid_status_rejected():
    """Unknown status strings like 'BANANA' should return 422."""
    p = _create()
    r = client.put(f"/parcels/{p['id']}/status", json={"status": "BANANA"})
    assert r.status_code == 422
    assert "Invalid status" in r.json()["detail"]


def test_invalid_transition_rejected():
    """Skipping states (CREATED -> DELIVERED) should return 409."""
    p = _create()
    r = client.put(f"/parcels/{p['id']}/status", json={"status": "DELIVERED"})
    assert r.status_code == 409
    assert "Cannot transition" in r.json()["detail"]


def test_unknown_parcel_404():
    assert client.get("/parcels/TEX-2026-999999").status_code == 404


def test_parcel_ids_are_unique_and_sequential():
    """Multiple creates should produce unique, incrementing IDs (no race condition)."""
    p1 = _create()
    p2 = _create()
    p3 = _create()

    assert p1["id"] != p2["id"]
    assert p2["id"] != p3["id"]

    # IDs follow TEX-2026-NNNNNN format and are strictly increasing
    def seq_num(pid: str) -> int:
        return int(pid.split("-")[-1])

    assert seq_num(p2["id"]) > seq_num(p1["id"])
    assert seq_num(p3["id"]) > seq_num(p2["id"])
