"""Integration tests for the API endpoints.

This module contains integration tests for the API endpoints.
"""

# Make sure fixtures are available even if tests/conftest.py is missed
pytest_plugins = ["tests.fixtures"]

import pytest
from httpx import AsyncClient

from database.connection import get_db_session
from main import app

# Run with anyio, but force asyncio backend to avoid duplicate [trio] runs
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(override_get_db):
    """Create an async test client for the FastAPI application.

    This wires the DB dependency override so API routes use the test session.
    """
    app.dependency_overrides[get_db_session] = override_get_db
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides = {}


class TestNotificationEndpoints:
    """Tests for the notification endpoints."""

    async def test_send_notification(
        self, client, sample_templates, sample_preferences
    ):
        payload = {
            "user_id": 101,
            "template_id": sample_templates[0].id,
            "type": "email",
            "content": "Test Content",
        }
        resp = await client.post("/api/v1/notifications/send", json=payload)
        assert resp.status_code == 202
        body = resp.json()
        assert "notification_id" in body
        assert "message" in body

    async def test_get_notification(self, client, sample_notifications):
        target_id = sample_notifications[0].id
        resp = await client.get(f"/api/v1/notifications/{target_id}")
        assert resp.status_code == 200
        body = resp.json()
        # API returns IDs as strings → cast before asserting
        assert int(body["id"]) == target_id
        assert int(body["user_id"]) == sample_notifications[0].user_id
        assert body["status"] == sample_notifications[0].status

    async def test_list_user_notifications(self, client, sample_notifications):
        resp = await client.get("/api/v1/notifications/user/101")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] > 0
        assert len(data["items"]) > 0
        assert all(int(item["user_id"]) == 101 for item in data["items"])

    async def test_update_notification_status(self, client, sample_notifications):
        target_id = sample_notifications[1].id
        resp = await client.put(
            f"/api/v1/notifications/{target_id}/status", json={"status": "failed"}
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["message"] == "Notification status updated"
        assert int(body["notification_id"]) == target_id


class TestTemplateEndpoints:
    """Tests for the template endpoints."""

    async def test_list_templates(self, client, sample_templates):
        resp = await client.get("/api/v1/templates")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] > 0
        assert len(data["items"]) > 0
        names = [t["name"] for t in data["items"]]
        assert sample_templates[0].name in names

    async def test_create_template(self, client):
        template_data = {
            "name": "Test Template",
            "subject": "Test Subject",
            "body": "Test Body",
            "type": "email",
            "variables": {"test": "string"},
        }
        resp = await client.post("/api/v1/templates", json=template_data)
        assert resp.status_code == 201
        body = resp.json()
        assert body["message"] == "Template created"
        assert "template_id" in body

    async def test_get_template(self, client, sample_templates):
        template_id = sample_templates[0].id
        resp = await client.get(f"/api/v1/templates/{template_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert int(body["id"]) == template_id
        assert body["name"] == sample_templates[0].name
        assert body["type"] == sample_templates[0].type

    async def test_update_template(self, client):
        created = (
            await client.post(
                "/api/v1/templates",
                json={
                    "name": "To Update",
                    "subject": "S",
                    "body": "B",
                    "type": "email",
                    "variables": {},
                },
            )
        ).json()
        template_id = int(created["template_id"])

        resp = await client.put(
            f"/api/v1/templates/{template_id}",
            json={
                "name": "Updated Template",
                "subject": "Updated Subject",
                "body": "Updated Body",
                "type": "email",
                "variables": {"test": "string"},
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["message"] == "Template updated"
        assert int(body["template_id"]) == template_id

    async def test_delete_template(self, client):
        created = (
            await client.post(
                "/api/v1/templates",
                json={
                    "name": "To Delete",
                    "subject": "S",
                    "body": "B",
                    "type": "email",
                    "variables": {},
                },
            )
        ).json()
        template_id = int(created["template_id"])

        resp = await client.delete(f"/api/v1/templates/{template_id}")
        assert resp.status_code == 204


class TestPreferenceEndpoints:
    """Tests for the preference endpoints."""

    async def test_get_user_preferences(self, client, sample_preferences):
        resp = await client.get("/api/v1/preferences/user/101")
        assert resp.status_code == 200
        body = resp.json()
        assert int(body["user_id"]) == 101
        assert body["email_enabled"] is True
        assert body["sms_enabled"] is True
        assert body["push_enabled"] is False

    async def test_update_user_preferences(self, client, sample_preferences):
        resp = await client.put(
            "/api/v1/preferences/user/101",
            json={"email_enabled": False, "sms_enabled": True, "push_enabled": True},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["message"] == "User preferences updated"
        assert int(body["user_id"]) == 101


class TestHealthEndpoint:
    """Tests for the health endpoint."""

    async def test_health_check(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"


class TestRootEndpoint:
    """Tests for the root endpoint."""

    async def test_root(self, client):
        resp = await client.get("/")
        assert resp.status_code == 200
        body = resp.json()
        assert "message" in body
        assert "docs" in body
        assert "redoc" in body
