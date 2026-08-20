"""Shared pytest fixtures for the ParcelTrack test suite.

The service uses a persistent on-disk SQLite database (parceltrack.db) and Dev A
wired webhook dispatch into PUT /parcels/{id}/status via a BackgroundTask.
TestClient blocks until background tasks finish. If a stale *active* webhook
subscription is left in the DB from a previous (possibly interrupted) run, the
existing test_parcels.py status-update test would fire a real webhook to a dead
callback URL and retry with the real backoff schedule (10/30/90/270s) — which
looks exactly like the whole suite hanging.

This session-scoped autouse fixture guarantees the webhook tables are empty
before ANY test runs, so test_parcels.py never triggers a real network call.
Per-test isolation is still handled by the fixture inside test_webhooks.py.
"""
import pytest

from app.db import engine, init_db, webhook_deliveries, webhook_subscriptions


@pytest.fixture(scope="session", autouse=True)
def _reset_webhook_state():
    init_db()
    with engine.begin() as conn:
        conn.execute(webhook_deliveries.delete())
        conn.execute(webhook_subscriptions.delete())
    yield
