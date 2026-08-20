"""Parcel status definitions and state-machine transition rules.

This module centralises all valid parcel statuses and the allowed transitions
between them.  The transition map acts as a simple state machine — any
transition not listed here is considered invalid.
"""

from enum import Enum


class ParcelStatus(str, Enum):
    """Valid parcel statuses in the system."""

    CREATED = "CREATED"
    PICKED_UP = "PICKED_UP"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    FAILED_DELIVERY = "FAILED_DELIVERY"
    RETURNED = "RETURNED"
    CANCELLED = "CANCELLED"


# State machine: maps a current status to the set of statuses it can transition to.
TRANSITIONS: dict[ParcelStatus, set[ParcelStatus]] = {
    ParcelStatus.CREATED: {
        ParcelStatus.PICKED_UP,
        ParcelStatus.CANCELLED,
    },
    ParcelStatus.PICKED_UP: {
        ParcelStatus.OUT_FOR_DELIVERY,
        ParcelStatus.RETURNED,
        ParcelStatus.CANCELLED,
    },
    ParcelStatus.OUT_FOR_DELIVERY: {
        ParcelStatus.DELIVERED,
        ParcelStatus.FAILED_DELIVERY,
    },
    ParcelStatus.FAILED_DELIVERY: {
        ParcelStatus.OUT_FOR_DELIVERY,  # retry delivery
        ParcelStatus.RETURNED,
    },
    # Terminal states — no further transitions allowed.
    ParcelStatus.DELIVERED: set(),
    ParcelStatus.RETURNED: set(),
    ParcelStatus.CANCELLED: set(),
}


def is_valid_status(value: str) -> bool:
    """Check whether a string is a recognised ParcelStatus value."""
    return value in ParcelStatus._value2member_map_


def is_valid_transition(current: str, target: str) -> bool:
    """Return True if transitioning from *current* to *target* is allowed.

    Both values must be valid ParcelStatus strings.
    """
    try:
        current_status = ParcelStatus(current)
        target_status = ParcelStatus(target)
    except ValueError:
        return False
    return target_status in TRANSITIONS.get(current_status, set())
