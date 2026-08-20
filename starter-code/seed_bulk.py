"""Seed bulk data for presentation — lots of parcels across Aug 10-20, 2026.

Usage:  python seed_bulk.py
Run from starter-code/ directory.

Creates ~300 parcels across 10 days with realistic distribution:
- 8 riders
- 3 merchants
- Mix of normal + flagged cases per day
- Varying parcel counts per rider per day

Re-running is safe: deletes bulk parcel ids first (TEX-2026-009xxx).
"""
import os
import random
import sys
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.db import cod_collections, engine, init_db, parcels, status_history

BKK = timezone(timedelta(hours=7))

RIDERS = ["R-005", "R-009", "R-017", "R-023", "R-031", "R-042", "R-058", "R-064"]
MERCHANTS = ["M-100", "M-113", "M-121"]
DISTRICTS = ["Bang Rak", "Huai Khwang", "Chatuchak", "Watthana", "Din Daeng",
             "Phaya Thai", "Lat Phrao", "Bang Na", "Sathon", "Silom",
             "Thon Buri", "Bang Kapi", "Prawet", "Khlong Toei"]
NAMES = ["Somchai P.", "Pranee S.", "Nattapong K.", "Suda W.", "Anucha T.",
         "Malee C.", "Kittipong R.", "Orawan M.", "Wichai D.", "Naree B.",
         "Piyawan L.", "Thanakorn J.", "Supaporn V.", "Kanchana N."]
COD_AMOUNTS = [95, 150, 199, 250, 299, 320, 350, 420, 450, 499, 560, 620,
               650, 670, 750, 780, 890, 990, 1100, 1200, 1350, 1500, 1800, 2500]

random.seed(42)  # reproducible


def z(dt_bkk: datetime) -> str:
    """Bangkok-aware datetime -> naive-UTC + 'Z' string."""
    return dt_bkk.astimezone(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


def main():
    init_db()

    # Generate parcels for Aug 10-20 (11 days)
    all_parcels = []
    parcel_counter = 9001  # TEX-2026-009001, 009002, ...

    for day_offset in range(11):  # Aug 10 to Aug 20
        base_date = datetime(2026, 8, 10 + day_offset, tzinfo=BKK)

        # Each rider gets 2-6 parcels per day (random)
        for rider in RIDERS:
            num_parcels = random.randint(2, 6)

            for j in range(num_parcels):
                pid = f"TEX-2026-{parcel_counter:06d}"
                parcel_counter += 1

                merchant = random.choice(MERCHANTS)
                cod_amount = random.choice(COD_AMOUNTS)

                # Delivery time: between 08:00 and 19:50 BKK
                hour = random.randint(8, 19)
                minute = random.randint(0, 59)
                delivered_at = base_date.replace(hour=hour, minute=minute, second=0)

                # Some deliveries after 20:00 (belong to next day)
                if random.random() < 0.08:  # ~8% after cutoff
                    delivered_at = base_date.replace(hour=20, minute=random.randint(1, 59), second=0)

                # Decide if collection is recorded
                # ~95% have collection, ~5% missing
                has_collection = random.random() > 0.05

                # Decide if amount matches
                # ~90% exact, ~7% short, ~3% over
                if has_collection:
                    roll = random.random()
                    if roll < 0.90:
                        recorded_amount = cod_amount
                    elif roll < 0.97:
                        # Short by 30-300 THB
                        short_by = random.choice([30, 50, 80, 100, 120, 150, 200, 250, 300])
                        recorded_amount = max(0, cod_amount - short_by)
                    else:
                        # Over by small amount (rare)
                        recorded_amount = cod_amount + random.choice([10, 20, 30])
                else:
                    recorded_amount = None

                recorded_at = None
                if recorded_amount is not None:
                    recorded_at = delivered_at + timedelta(minutes=random.randint(2, 8))

                all_parcels.append({
                    "id": pid,
                    "merchant_id": merchant,
                    "rider_id": rider,
                    "cod_amount": float(cod_amount),
                    "recorded_amount": float(recorded_amount) if recorded_amount is not None else None,
                    "delivered_at": delivered_at,
                    "recorded_at": recorded_at,
                })

    # Clean existing bulk data
    ids = [p["id"] for p in all_parcels]

    with engine.begin() as conn:
        # Delete in batches (SQLite has variable limit)
        batch_size = 500
        for i in range(0, len(ids), batch_size):
            batch = ids[i:i + batch_size]
            conn.execute(cod_collections.delete().where(cod_collections.c.parcel_id.in_(batch)))
            conn.execute(status_history.delete().where(status_history.c.parcel_id.in_(batch)))
            conn.execute(parcels.delete().where(parcels.c.id.in_(batch)))

        n_parcels = 0
        n_collections = 0

        for i, p in enumerate(all_parcels):
            delivered = p["delivered_at"]
            created = delivered - timedelta(days=1, hours=random.randint(1, 4))
            picked = delivered - timedelta(hours=random.randint(2, 5))
            out = delivered - timedelta(minutes=random.randint(20, 60))

            conn.execute(parcels.insert().values(
                id=p["id"],
                merchant_id=p["merchant_id"],
                recipient_name=random.choice(NAMES),
                recipient_phone=f"08{random.randint(10000000, 99999999)}",
                address=f"{random.randint(1, 999)} {random.choice(['Sukhumvit', 'Rama IV', 'Silom', 'Sathorn', 'Phetchaburi'])} Rd",
                district=random.choice(DISTRICTS),
                cod_amount=p["cod_amount"],
                status="DELIVERED",
                rider_id=p["rider_id"],
                created_at=z(created),
                updated_at=z(delivered),
            ))
            n_parcels += 1

            # Status history
            for status, at in (("CREATED", created), ("PICKED_UP", picked),
                               ("OUT_FOR_DELIVERY", out), ("DELIVERED", delivered)):
                conn.execute(status_history.insert().values(
                    parcel_id=p["id"], status=status, note=None, at=z(at)))

            # COD collection
            if p["recorded_amount"] is not None:
                conn.execute(cod_collections.insert().values(
                    parcel_id=p["id"],
                    rider_id=p["rider_id"],
                    amount=p["recorded_amount"],
                    collected_at=z(p["recorded_at"]),
                ))
                n_collections += 1

    # Summary stats
    missing = n_parcels - n_collections
    print(f"Bulk data seeded successfully!")
    print(f"  {n_parcels} parcels (TEX-2026-009001 to TEX-2026-{8999 + n_parcels:06d})")
    print(f"  {n_collections} COD collections ({missing} missing)")
    print(f"  {len(RIDERS)} riders, {len(MERCHANTS)} merchants")
    print(f"  Covering: 2026-08-10 to 2026-08-20 (11 settlement days)")
    print()
    print("Try these dates in /finance:")
    for day in range(10, 21):
        print(f"  2026-08-{day:02d}")


if __name__ == "__main__":
    main()
