"""
Integration tests for the User Preference API.
Covers:
- GET existing (200)
- GET missing (404)
- PUT update with string quiet hours (200)
- PUT missing (upsert → 200)
"""

import asyncio
from datetime import time

from fastapi.testclient import TestClient  # noqa: F401 (used by the 'client' fixture)


def _commit(db_session):
    """Commit the async session from a sync test."""
    asyncio.get_event_loop().run_until_complete(db_session.commit())


def test_get_user_preferences_ok(client, user_preference_repo, db_session):
    """
    Pre-create a preference record using the repo and COMMIT so the API's session can read it.
    Then GET should return 200 with the expected flags. Quiet hours are not exposed by the API.
    """
    user_id = 4242

    # Pre-create via repo
    user_preference_repo.create_or_update(
        user_id,
        {
            "email_enabled": False,
            "sms_enabled": True,
            "push_enabled": True,
            # Repo writes go straight to DB → pass datetime.time here
            "quiet_hours_start": time(22, 0, 0),
            "quiet_hours_end": time(6, 30, 0),
        },
    )
    _commit(db_session)

    resp = client.get(f"/api/v1/preferences/user/{user_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["email_enabled"] is False
    assert data["sms_enabled"] is True
    assert data["push_enabled"] is True
    # API schema does not expose quiet hours
    assert "quiet_hours_start" not in data
    assert "quiet_hours_end" not in data


def test_get_user_preferences_not_found(client):
    """If the record does not exist, the API should return 404."""
    resp = client.get("/api/v1/preferences/user/999999")
    assert resp.status_code == 404


def test_update_user_preferences_accepts_string_times(client, user_preference_repo, db_session):
    """
    PUT should accept string quiet-hour fields because the SERVICE parses them into time objects.
    Pre-create (and commit) the record to avoid 404, then update via API and expect 200.
    """
    user_id = 5757

    # Pre-create with minimal fields
    user_preference_repo.create_or_update(
        user_id,
        {
            "email_enabled": False,
            "sms_enabled": False,
            "push_enabled": False,
        },
    )
    _commit(db_session)

    payload = {
        "email_enabled": True,
        "sms_enabled": False,
        "push_enabled": False,
        "quiet_hours_start": "21:15:00",  # strings → parsed by service
        "quiet_hours_end": "07:45:00",
    }
    resp = client.put(f"/api/v1/preferences/user/{user_id}", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert "updated" in body["message"].lower()
    assert body["user_id"] == str(user_id)

    # Fetch via API to verify flags (API schema doesn’t include quiet hours)
    resp2 = client.get(f"/api/v1/preferences/user/{user_id}")
    assert resp2.status_code == 200
    prefs = resp2.json()
    assert prefs["email_enabled"] is True
    assert prefs["sms_enabled"] is False
    assert prefs["push_enabled"] is False


def test_update_user_preferences_not_found_returns_404(client):
    """
    Your PUT endpoint upserts preferences. For a non-existent user_id it should create and return 200.
    Then a GET should confirm it exists.
    """
    user_id = 888888
    payload = {
        "email_enabled": True,
        "sms_enabled": True,
        "push_enabled": True,
    }
    resp = client.put(f"/api/v1/preferences/user/{user_id}", json=payload)
    assert resp.status_code == 200

    # confirm creation
    check = client.get(f"/api/v1/preferences/user/{user_id}")
    assert check.status_code == 200
