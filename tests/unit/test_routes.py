"""
Route-level tests for api/v1/routes.py focusing on validation errors, not-found
cases, and exception propagation from services.

These tests override the route dependencies (NotificationService, UserPreferenceService)
with AsyncMocks to avoid hitting the real DB/repositories.
"""

from __future__ import annotations

from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from api.v1.routes import get_notification_service, get_user_pref_service
from main import app


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    """Force asyncio backend for anyio."""

    return "asyncio"


def _make_notif_service(**overrides: Dict[str, Any]) -> MagicMock:
    """Create a mocked NotificationService with AsyncMock methods.

    Args:
        **overrides: Optional mapping of method name to either:
            - a return value (assigned to .return_value), or
            - a callable (assigned to .side_effect).

    Returns:
        MagicMock: Mocked NotificationService with configured behaviors.
    """
    svc = MagicMock(name="NotificationService")
    svc.send_notification = AsyncMock(name="send_notification")
    svc.get_notification = AsyncMock(name="get_notification")
    svc.get_user_notifications = AsyncMock(name="get_user_notifications")
    svc.update_notification_status = AsyncMock(name="update_notification_status")
    svc.get_all_templates = AsyncMock(name="get_all_templates")
    svc.get_template = AsyncMock(name="get_template")
    svc.create_template = AsyncMock(name="create_template")
    svc.update_template = AsyncMock(name="update_template")
    svc.delete_template = AsyncMock(name="delete_template")

    for k, v in overrides.items():
        attr = getattr(svc, k)
        if callable(v):
            attr.side_effect = v
        else:
            attr.return_value = v

    return svc


def _make_pref_service(**overrides: Dict[str, Any]) -> MagicMock:
    """Create a mocked UserPreferenceService with AsyncMock methods.

    Args:
        **overrides: Optional mapping of method name to either:
            - a return value (assigned to .return_value), or
            - a callable (assigned to .side_effect).

    Returns:
        MagicMock: Mocked UserPreferenceService with configured behaviors.
    """
    svc = MagicMock(name="UserPreferenceService")
    svc.get_user_preferences = AsyncMock(name="get_user_preferences")
    svc.update_user_preferences = AsyncMock(name="update_user_preferences")

    for k, v in overrides.items():
        attr = getattr(svc, k)
        if callable(v):
            attr.side_effect = v
        else:
            attr.return_value = v

    return svc


@pytest.fixture
async def client():
    """Provide an AsyncClient with dependency overrides cleared after use."""

    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides = {}


# ========================================
# /api/v1/notifications/send (POST)
# ========================================
async def test_send_notification_invalid_ids_returns_400(client):
    """Return 400 when user_id/template_id are not integers."""

    payload = {
        "user_id": "abc",
        "template_id": "xyz",
        "type": "email",
        "content": "Hello",
    }
    resp = await client.post("/api/v1/notifications/send", json=payload)
    assert resp.status_code == 400
    assert "`user_id` and `template_id` must be integers." in resp.text


async def test_send_notification_service_raises_http_400_is_propagated(client):
    """Propagate HTTP 400 raised by the service (e.g., disabled channel)."""

    svc = _make_notif_service(
        send_notification=lambda *_a, **_k: (_ for _ in ()).throw(
            HTTPException(status_code=400, detail="User has disabled push notifications")
        )
    )
    app.dependency_overrides[get_notification_service] = lambda: svc

    payload = {
        "user_id": 101,
        "template_id": 1,
        "type": "push",
        "content": "Hi",
    }
    resp = await client.post("/api/v1/notifications/send", json=payload)
    assert resp.status_code == 400
    assert "disabled push notifications" in resp.text


# ========================================
# /api/v1/notifications/{id} (GET)
# ========================================
async def test_get_notification_invalid_id_returns_400(client):
    """Return 400 when id is not an integer."""

    resp = await client.get("/api/v1/notifications/not-an-int")
    assert resp.status_code == 400
    assert "`id` must be an integer." in resp.text


async def test_get_notification_not_found_returns_404(client):
    """Return 404 when the service returns None."""

    svc = _make_notif_service(get_notification=None)
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.get("/api/v1/notifications/9999")
    assert resp.status_code == 404
    assert "Notification not found" in resp.text


# ========================================
# /api/v1/notifications/user/{user_id} (GET)
# ========================================
async def test_list_user_notifications_invalid_user_id_returns_400(client):
    """Return 400 when user_id is not an integer."""

    resp = await client.get("/api/v1/notifications/user/abc")
    assert resp.status_code == 400
    assert "`user_id` must be an integer." in resp.text


async def test_list_user_notifications_success_minimal(client):
    """Return 200 with empty pagination shape if no items."""

    svc = _make_notif_service(get_user_notifications=[])
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.get("/api/v1/notifications/user/101?skip=0&limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []


# ========================================
# /api/v1/notifications/{id}/status (PUT)
# ========================================
async def test_update_notification_status_invalid_id_returns_400(client):
    """Return 400 when id is not an integer."""

    resp = await client.put(
        "/api/v1/notifications/not-an-int/status",
        json={"status": "failed"},
    )
    assert resp.status_code == 400
    assert "`id` must be an integer." in resp.text


async def test_update_notification_status_not_found_returns_404(client):
    """Return 404 when the service returns None."""

    svc = _make_notif_service(update_notification_status=None)
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.put(
        "/api/v1/notifications/123/status",
        json={"status": "failed"},
    )
    assert resp.status_code == 404
    assert "Notification not found" in resp.text


# ========================================
# /api/v1/templates (GET)
# ========================================
async def test_list_templates_success_minimal(client):
    """Return 200 with empty pagination shape when no templates exist."""

    svc = _make_notif_service(get_all_templates=[])
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.get("/api/v1/templates?skip=0&limit=2")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []


# ========================================
# /api/v1/templates (POST)
# ========================================
async def test_create_template_service_raises_500_is_propagated():
    """Ensure non-HTTP exceptions raised by service result in a 500 response.

    We must construct an AsyncClient with ASGITransport(raise_app_exceptions=False)
    so httpx does NOT re-raise the server exception and instead returns the 500.
    """

    async def _boom(*_a, **_k):
        raise RuntimeError("boom")

    svc = _make_notif_service(create_template=_boom)
    app.dependency_overrides[get_notification_service] = lambda: svc

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/templates",
            json={
                "name": "N",
                "subject": "S",
                "body": "B",
                "type": "email",
                "variables": {},
            },
        )

    assert resp.status_code == 500
    assert "Internal Server Error" in resp.text


# ========================================
# /api/v1/templates/{id} (GET)
# ========================================
async def test_get_template_invalid_id_returns_400(client):
    """Return 400 when id is not an integer."""

    resp = await client.get("/api/v1/templates/not-an-int")
    assert resp.status_code == 400
    assert "`id` must be an integer." in resp.text


async def test_get_template_not_found_returns_404(client):
    """Return 404 when the service returns None."""

    svc = _make_notif_service(get_template=None)
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.get("/api/v1/templates/321")
    assert resp.status_code == 404
    assert "Template not found" in resp.text


# ========================================
# /api/v1/templates/{id} (PUT)
# ========================================
async def test_update_template_invalid_id_returns_400(client):
    """Return 400 when id is not an integer."""

    resp = await client.put("/api/v1/templates/not-an-int", json={"name": "X"})
    assert resp.status_code == 400
    assert "`id` must be an integer." in resp.text


async def test_update_template_not_found_returns_404(client):
    """Return 404 when service indicates template does not exist."""

    svc = _make_notif_service(update_template=None)
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.put("/api/v1/templates/999", json={"name": "Updated"})
    assert resp.status_code == 404
    assert "Template not found" in resp.text


# ========================================
# /api/v1/templates/{id} (DELETE)
# ========================================
async def test_delete_template_invalid_id_returns_400(client):
    """Return 400 when id is not an integer."""

    resp = await client.delete("/api/v1/templates/not-an-int")
    assert resp.status_code == 400
    assert "`id` must be an integer." in resp.text


async def test_delete_template_not_found_returns_404(client):
    """Return 404 when delete_template returns False."""

    svc = _make_notif_service(delete_template=False)
    app.dependency_overrides[get_notification_service] = lambda: svc

    resp = await client.delete("/api/v1/templates/777")
    assert resp.status_code == 404
    assert "Template not found" in resp.text


# ========================================
# /api/v1/preferences/user/{user_id} (GET)
# ========================================
async def test_get_user_preferences_invalid_user_id_returns_400(client):
    """Return 400 when user_id is not an integer."""

    resp = await client.get("/api/v1/preferences/user/not-int")
    assert resp.status_code == 400
    assert "`user_id` must be an integer." in resp.text


async def test_get_user_preferences_not_found_returns_404(client):
    """Return 404 when get_user_preferences returns None."""

    svc = _make_pref_service(get_user_preferences=None)
    app.dependency_overrides[get_user_pref_service] = lambda: svc

    resp = await client.get("/api/v1/preferences/user/101")
    assert resp.status_code == 404
    assert "User preferences not found" in resp.text


# ========================================
# /api/v1/preferences/user/{user_id} (PUT)
# ========================================
async def test_update_user_preferences_invalid_user_id_returns_400(client):
    """Return 400 when user_id is not an integer."""

    resp = await client.put(
        "/api/v1/preferences/user/abc",
        json={"email_enabled": False},
    )
    assert resp.status_code == 400
    assert "`user_id` must be an integer." in resp.text


async def test_update_user_preferences_service_raises_http_500_bubbles(client):
    """Propagate HTTP 500 raised by the service."""

    svc = _make_pref_service(
        update_user_preferences=lambda *_a, **_k: (_ for _ in ()).throw(
            HTTPException(status_code=500, detail="DB down")
        )
    )
    app.dependency_overrides[get_user_pref_service] = lambda: svc

    resp = await client.put(
        "/api/v1/preferences/user/101",
        json={"email_enabled": True, "sms_enabled": True, "push_enabled": False},
    )
    assert resp.status_code == 500
    assert "DB down" in resp.text
