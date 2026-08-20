"""Utility helpers for ParcelTrack.

Money conversion: the system stores new monetary values as integer satang
(1 THB = 100 satang) to avoid floating-point precision errors.
The existing API accepts/returns THB as float for backward compatibility,
so conversion helpers are needed at the boundary.

Timezone handling: all stored timestamps are naive-UTC ISO strings ending in "Z"
for backward compatibility.  Internally we use timezone-aware datetimes
(datetime.now(timezone.utc)) to avoid the deprecated datetime.utcnow() and to
support correct Bangkok (UTC+7) conversions for COD cutoff logic.
"""

from datetime import datetime, timedelta, timezone

# ─── Timezone constants ────────────────────────────────────────────────────────
UTC = timezone.utc
BANGKOK_TZ = timezone(timedelta(hours=7))

# COD daily cutoff: 20:00 Bangkok time.  Collections after this time belong to
# the next settlement day.
COD_CUTOFF_HOUR = 20


# ─── Money helpers ─────────────────────────────────────────────────────────────

def thb_to_satang(thb: float) -> int:
    """Convert a THB float value to integer satang.

    Uses round() to handle floating-point representation issues
    (e.g. 5.60 * 100 = 559.9999... → round → 560).
    """
    return round(thb * 100)


def satang_to_thb(satang: int) -> float:
    """Convert integer satang back to THB float for API responses."""
    return satang / 100


# ─── Timezone helpers ──────────────────────────────────────────────────────────

def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime.

    Replaces the deprecated datetime.utcnow() (removed in Python 3.12+).
    """
    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Return current UTC time as a naive-ISO string ending in 'Z'.

    This matches the storage format used throughout the system for backward
    compatibility (e.g. '2026-08-20T13:45:00Z').
    """
    dt = utc_now()
    return dt.replace(tzinfo=None).isoformat() + "Z"


def to_bangkok(dt: datetime) -> datetime:
    """Convert a datetime to Asia/Bangkok (UTC+7).

    Accepts both timezone-aware and naive datetimes.  Naive datetimes are
    assumed to be UTC (matching the 'Z'-suffix storage convention).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(BANGKOK_TZ)


def is_past_cod_cutoff(dt: datetime) -> bool:
    """Check whether *dt* is past the daily COD cutoff (20:00 Bangkok).

    Used to determine if a COD collection should settle today or roll to
    the next business day.
    """
    bkk = to_bangkok(dt)
    return bkk.hour >= COD_CUTOFF_HOUR
