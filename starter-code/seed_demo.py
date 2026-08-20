"""Seed demo data for August 2026 — presentation and testing.

Usage:  python seed_demo.py
Run from starter-code/ directory.

Creates parcels delivered across Aug 18-20, 2026 with:
- Multiple riders (R-005, R-009, R-017, R-023, R-031)
- Multiple merchants (M-100, M-113, M-121)
- Normal COD collections + flagged cases (variance, missing)
- Data that crosses 20:00 BKK cutoff to demonstrate settlement day boundary

Re-running is safe: deletes demo parcel ids first.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.db import cod_collections, engine, init_db, parcels, status_history

BKK = timezone(timedelta(hours=7))

DISTRICTS = ["Bang Rak", "Huai Khwang", "Chatuchak", "Watthana", "Din Daeng",
             "Phaya Thai", "Lat Phrao", "Bang Na", "Sathon", "Silom"]
NAMES = ["Somchai P.", "Pranee S.", "Nattapong K.", "Suda W.", "Anucha T.",
         "Malee C.", "Kittipong R.", "Orawan M.", "Wichai D.", "Naree B."]
PHONES = ["0812345678", "0898765432", "0856781234", "0834567890", "0867890123",
          "0823456789", "0845678901", "0876543210", "0801234567", "0889012345"]


def z(dt_bkk: datetime) -> str:
    """Bangkok-aware datetime -> naive-UTC + 'Z' string (same format as the service)."""
    return dt_bkk.astimezone(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


# ─── DEMO DATA DEFINITION ────────────────────────────────────────────────────
# Each entry: (parcel_id, merchant_id, rider_id, cod_amount_thb, recorded_amount_thb or None, delivered_at_bkk, recorded_at_bkk or None)

DEMO_PARCELS = [
    # ═══ Settlement Day 2026-08-18 (deliveries between Aug 17 20:00 and Aug 18 20:00 BKK) ═══

    # R-005: 6 parcels, all collected correctly
    ("TEX-2026-008001", "M-100", "R-005", 450, 450, "2026-08-18T09:15:00+07:00", "2026-08-18T09:18:00+07:00"),
    ("TEX-2026-008002", "M-113", "R-005", 890, 890, "2026-08-18T10:30:00+07:00", "2026-08-18T10:33:00+07:00"),
    ("TEX-2026-008003", "M-100", "R-005", 1500, 1500, "2026-08-18T11:45:00+07:00", "2026-08-18T11:48:00+07:00"),
    ("TEX-2026-008004", "M-121", "R-005", 320, 320, "2026-08-18T13:20:00+07:00", "2026-08-18T13:24:00+07:00"),
    ("TEX-2026-008005", "M-100", "R-005", 750, 750, "2026-08-18T15:10:00+07:00", "2026-08-18T15:13:00+07:00"),
    ("TEX-2026-008006", "M-113", "R-005", 280, 280, "2026-08-18T17:00:00+07:00", "2026-08-18T17:03:00+07:00"),

    # R-009: 5 parcels, 1 short by 200 THB (flagged: variance)
    ("TEX-2026-008007", "M-100", "R-009", 660, 660, "2026-08-18T09:40:00+07:00", "2026-08-18T09:44:00+07:00"),
    ("TEX-2026-008008", "M-121", "R-009", 1200, 1000, "2026-08-18T11:05:00+07:00", "2026-08-18T11:08:00+07:00"),  # short 200
    ("TEX-2026-008009", "M-113", "R-009", 430, 430, "2026-08-18T12:50:00+07:00", "2026-08-18T12:54:00+07:00"),
    ("TEX-2026-008010", "M-100", "R-009", 550, 550, "2026-08-18T14:30:00+07:00", "2026-08-18T14:33:00+07:00"),
    ("TEX-2026-008011", "M-121", "R-009", 780, 780, "2026-08-18T16:15:00+07:00", "2026-08-18T16:18:00+07:00"),

    # R-017: 4 parcels, 1 missing collection (flagged: missing)
    ("TEX-2026-008012", "M-100", "R-017", 990, 990, "2026-08-18T09:50:00+07:00", "2026-08-18T09:53:00+07:00"),
    ("TEX-2026-008013", "M-113", "R-017", 1350, None, "2026-08-18T11:30:00+07:00", None),  # missing collection!
    ("TEX-2026-008014", "M-121", "R-017", 450, 450, "2026-08-18T14:00:00+07:00", "2026-08-18T14:04:00+07:00"),
    ("TEX-2026-008015", "M-100", "R-017", 620, 620, "2026-08-18T16:40:00+07:00", "2026-08-18T16:43:00+07:00"),

    # R-023: 5 parcels, all correct
    ("TEX-2026-008016", "M-113", "R-023", 890, 890, "2026-08-18T09:25:00+07:00", "2026-08-18T09:28:00+07:00"),
    ("TEX-2026-008017", "M-100", "R-023", 450, 450, "2026-08-18T10:55:00+07:00", "2026-08-18T10:58:00+07:00"),
    ("TEX-2026-008018", "M-121", "R-023", 1100, 1100, "2026-08-18T13:10:00+07:00", "2026-08-18T13:14:00+07:00"),
    ("TEX-2026-008019", "M-100", "R-023", 320, 320, "2026-08-18T15:30:00+07:00", "2026-08-18T15:33:00+07:00"),
    ("TEX-2026-008020", "M-113", "R-023", 560, 560, "2026-08-18T17:45:00+07:00", "2026-08-18T17:48:00+07:00"),

    # R-031: 3 parcels, all correct
    ("TEX-2026-008021", "M-100", "R-031", 1800, 1800, "2026-08-18T10:00:00+07:00", "2026-08-18T10:04:00+07:00"),
    ("TEX-2026-008022", "M-121", "R-031", 650, 650, "2026-08-18T13:45:00+07:00", "2026-08-18T13:48:00+07:00"),
    ("TEX-2026-008023", "M-113", "R-031", 420, 420, "2026-08-18T16:20:00+07:00", "2026-08-18T16:23:00+07:00"),

    # ═══ Settlement Day 2026-08-19 (deliveries between Aug 18 20:00 and Aug 19 20:00 BKK) ═══

    # R-005: 4 parcels
    ("TEX-2026-008024", "M-100", "R-005", 560, 560, "2026-08-19T08:45:00+07:00", "2026-08-19T08:48:00+07:00"),
    ("TEX-2026-008025", "M-121", "R-005", 1100, 1100, "2026-08-19T10:20:00+07:00", "2026-08-19T10:23:00+07:00"),
    ("TEX-2026-008026", "M-113", "R-005", 780, 780, "2026-08-19T13:30:00+07:00", "2026-08-19T13:33:00+07:00"),
    ("TEX-2026-008027", "M-100", "R-005", 350, 350, "2026-08-19T16:00:00+07:00", "2026-08-19T16:03:00+07:00"),

    # R-009: 3 parcels, all correct
    ("TEX-2026-008028", "M-113", "R-009", 990, 990, "2026-08-19T09:10:00+07:00", "2026-08-19T09:14:00+07:00"),
    ("TEX-2026-008029", "M-100", "R-009", 450, 450, "2026-08-19T12:40:00+07:00", "2026-08-19T12:43:00+07:00"),
    ("TEX-2026-008030", "M-121", "R-009", 670, 670, "2026-08-19T15:55:00+07:00", "2026-08-19T15:58:00+07:00"),

    # R-017: 5 parcels, short 80 THB on one (flagged: variance)
    ("TEX-2026-008031", "M-100", "R-017", 1200, 1200, "2026-08-19T08:30:00+07:00", "2026-08-19T08:34:00+07:00"),
    ("TEX-2026-008032", "M-113", "R-017", 560, 480, "2026-08-19T10:50:00+07:00", "2026-08-19T10:53:00+07:00"),  # short 80
    ("TEX-2026-008033", "M-121", "R-017", 890, 890, "2026-08-19T13:15:00+07:00", "2026-08-19T13:18:00+07:00"),
    ("TEX-2026-008034", "M-100", "R-017", 320, 320, "2026-08-19T15:30:00+07:00", "2026-08-19T15:33:00+07:00"),
    ("TEX-2026-008035", "M-113", "R-017", 450, 450, "2026-08-19T17:20:00+07:00", "2026-08-19T17:23:00+07:00"),

    # R-031: 4 parcels, 1 missing collection (flagged)
    ("TEX-2026-008036", "M-100", "R-031", 750, 750, "2026-08-19T09:30:00+07:00", "2026-08-19T09:33:00+07:00"),
    ("TEX-2026-008037", "M-121", "R-031", 1500, None, "2026-08-19T11:45:00+07:00", None),  # missing!
    ("TEX-2026-008038", "M-113", "R-031", 430, 430, "2026-08-19T14:20:00+07:00", "2026-08-19T14:23:00+07:00"),
    ("TEX-2026-008039", "M-100", "R-031", 890, 890, "2026-08-19T16:50:00+07:00", "2026-08-19T16:53:00+07:00"),

    # ═══ Settlement Day 2026-08-20 (today! deliveries between Aug 19 20:00 and Aug 20 20:00 BKK) ═══

    # Parcels delivered after 20:00 on Aug 19 → belong to Aug 20 settlement day
    ("TEX-2026-008040", "M-100", "R-005", 990, 990, "2026-08-19T20:30:00+07:00", "2026-08-19T20:34:00+07:00"),
    ("TEX-2026-008041", "M-121", "R-009", 450, 450, "2026-08-19T21:00:00+07:00", "2026-08-19T21:04:00+07:00"),

    # Parcels delivered today (Aug 20) morning
    ("TEX-2026-008042", "M-113", "R-005", 670, 670, "2026-08-20T08:20:00+07:00", "2026-08-20T08:23:00+07:00"),
    ("TEX-2026-008043", "M-100", "R-017", 1350, 1350, "2026-08-20T09:15:00+07:00", "2026-08-20T09:18:00+07:00"),
    ("TEX-2026-008044", "M-121", "R-023", 780, 780, "2026-08-20T09:50:00+07:00", "2026-08-20T09:53:00+07:00"),
    ("TEX-2026-008045", "M-100", "R-031", 560, 560, "2026-08-20T10:30:00+07:00", "2026-08-20T10:33:00+07:00"),

    # Edge case: exactly at 20:00 on Aug 19 → belongs to Aug 20 (exclusive boundary)
    ("TEX-2026-008046", "M-113", "R-023", 320, 320, "2026-08-19T20:00:00+07:00", "2026-08-19T20:05:00+07:00"),
]


def main():
    init_db()
    ids = [p[0] for p in DEMO_PARCELS]

    with engine.begin() as conn:
        # Clean existing demo data
        conn.execute(cod_collections.delete().where(cod_collections.c.parcel_id.in_(ids)))
        conn.execute(status_history.delete().where(status_history.c.parcel_id.in_(ids)))
        conn.execute(parcels.delete().where(parcels.c.id.in_(ids)))

        n_parcels = 0
        n_collections = 0

        for i, (pid, merchant, rider, cod_amt, recorded_amt, delivered_str, recorded_str) in enumerate(DEMO_PARCELS):
            delivered = datetime.fromisoformat(delivered_str)
            created = delivered - timedelta(days=1, hours=2)
            picked = delivered - timedelta(hours=3)
            out = delivered - timedelta(minutes=40)

            conn.execute(parcels.insert().values(
                id=pid,
                merchant_id=merchant,
                recipient_name=NAMES[i % len(NAMES)],
                recipient_phone=PHONES[i % len(PHONES)],
                address=f"{100 + i} Sukhumvit Rd",
                district=DISTRICTS[i % len(DISTRICTS)],
                cod_amount=float(cod_amt),
                status="DELIVERED",
                rider_id=rider,
                created_at=z(created),
                updated_at=z(delivered),
            ))
            n_parcels += 1

            # Status history
            for status, at in (("CREATED", created), ("PICKED_UP", picked),
                               ("OUT_FOR_DELIVERY", out), ("DELIVERED", delivered)):
                conn.execute(status_history.insert().values(
                    parcel_id=pid, status=status, note=None, at=z(at)))

            # COD collection (if recorded)
            if recorded_amt is not None:
                recorded_at = datetime.fromisoformat(recorded_str)
                conn.execute(cod_collections.insert().values(
                    parcel_id=pid,
                    rider_id=rider,
                    amount=float(recorded_amt),
                    collected_at=z(recorded_at),
                ))
                n_collections += 1

    print(f"Demo data seeded successfully!")
    print(f"  {n_parcels} parcels (TEX-2026-008001 to TEX-2026-008046)")
    print(f"  {n_collections} COD collections ({n_parcels - n_collections} missing)")
    print()
    print("Settlement days with data:")
    print("  2026-08-18: 23 parcels (5 riders) — R-009 short 200 THB, R-017 missing 1 collection")
    print("  2026-08-19: 16 parcels (4 riders) — R-017 short 80 THB, R-031 missing 1 collection")
    print("  2026-08-20:  7 parcels (5 riders) — all correct (includes after-20:00 + edge case)")
    print()
    print("Test with:")
    print("  curl http://localhost:8000/cod/summary?date=2026-08-18")
    print("  curl http://localhost:8000/cod/summary?date=2026-08-19")
    print("  curl http://localhost:8000/cod/summary?date=2026-08-20")
    print("  Open http://localhost:8000/finance → pick date 2026-08-18")


if __name__ == "__main__":
    main()
