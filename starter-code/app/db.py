import sqlalchemy as sa
from sqlalchemy import event as sa_event

engine = sa.create_engine("sqlite:///parceltrack.db", connect_args={"check_same_thread": False})
metadata = sa.MetaData()


# Enable SQLite foreign key enforcement (disabled by default in SQLite)
@sa_event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

# Sequence table: provides atomic, auto-incrementing IDs to avoid race conditions.
# INSERT into this table returns a unique seq value regardless of concurrent requests.
parcel_seq = sa.Table(
    "parcel_seq", metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
)

parcels = sa.Table(
    "parcels", metadata,
    sa.Column("id", sa.String, primary_key=True, unique=True),  # e.g. TEX-2026-000123
    sa.Column("merchant_id", sa.String, nullable=False),   # M-100 etc.
    sa.Column("recipient_name", sa.String, nullable=False),
    sa.Column("recipient_phone", sa.String, nullable=False),
    sa.Column("address", sa.String, nullable=False),
    sa.Column("district", sa.String, nullable=False),
    sa.Column("cod_amount", sa.Float, nullable=False, default=0.0),  # legacy: THB float (kept for backward compat)
    sa.Column("cod_amount_satang", sa.Integer, nullable=False, server_default="0"),  # new: integer satang (1 THB = 100)
    sa.Column("status", sa.String, nullable=False, default="CREATED"),
    sa.Column("rider_id", sa.String, nullable=True),
    sa.Column("created_at", sa.String, nullable=False),
    sa.Column("updated_at", sa.String, nullable=False),
)

status_history = sa.Table(
    "status_history", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("parcel_id", sa.String, sa.ForeignKey("parcels.id"), nullable=False),
    sa.Column("status", sa.String, nullable=False),
    sa.Column("note", sa.String, nullable=True),
    sa.Column("at", sa.String, nullable=False),
)

cod_collections = sa.Table(
    "cod_collections", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("parcel_id", sa.String, sa.ForeignKey("parcels.id"), nullable=False),
    sa.Column("rider_id", sa.String, nullable=False),
    sa.Column("amount", sa.Float, nullable=False),            # legacy: THB float (kept for backward compat)
    sa.Column("amount_satang", sa.Integer, nullable=False, server_default="0"),  # new: integer satang
    sa.Column("collected_at", sa.String, nullable=False),
)

webhook_subscriptions = sa.Table(
    "webhook_subscriptions", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("merchant_id", sa.String, nullable=False, unique=True),
    sa.Column("callback_url", sa.String, nullable=False),
    sa.Column("secret", sa.String, nullable=False),
    sa.Column("active", sa.Boolean, nullable=False, default=True),
    sa.Column("created_at", sa.String, nullable=False),
    sa.Column("updated_at", sa.String, nullable=False),
)

webhook_deliveries = sa.Table(
    "webhook_deliveries", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("event_id", sa.String, nullable=False, index=True),
    sa.Column("merchant_id", sa.String, nullable=False, index=True),
    sa.Column("parcel_id", sa.String, nullable=False, index=True),
    sa.Column("status", sa.String, nullable=False),
    sa.Column("payload", sa.String, nullable=False),
    sa.Column("state", sa.String, nullable=False, default="pending"),
    sa.Column("attempts", sa.Integer, nullable=False, default=0),
    sa.Column("max_attempts", sa.Integer, nullable=False, default=5),
    sa.Column("next_attempt_at", sa.String, nullable=True),
    sa.Column("last_http_status", sa.Integer, nullable=True),
    sa.Column("last_error", sa.String, nullable=True),
    sa.Column("created_at", sa.String, nullable=False),
    sa.Column("delivered_at", sa.String, nullable=True),
    sa.Column("failed_at", sa.String, nullable=True),
)

cod_settlements = sa.Table(
    "cod_settlements", metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("rider_id", sa.String, nullable=False),
    sa.Column("date", sa.String, nullable=False),  # YYYY-MM-DD
    sa.Column("settled_at", sa.String, nullable=False),
    sa.Column("settled_by", sa.String, nullable=True),
    sa.UniqueConstraint("rider_id", "date", name="uq_rider_date"),
)


def init_db() -> None:
    metadata.create_all(engine)


def next_parcel_id(conn) -> str:
    """Generate the next parcel ID atomically using the sequence table.

    This avoids the race condition of count(*)+1 by relying on the database's
    autoincrement mechanism.  Two concurrent inserts will always get different
    sequence numbers.
    """
    result = conn.execute(parcel_seq.insert())
    seq = result.inserted_primary_key[0]
    return f"TEX-2026-{seq:06d}"
