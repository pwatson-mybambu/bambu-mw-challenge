"""
Integration tests for the notification API endpoints.
"""

import pytest
from fastapi.testclient import TestClient

from core.models import NotificationStatus, NotificationType


def test_send_notification(client, sample_template, sample_user_preference):
    """Test sending a notification."""
    # Prepare the request payload
    payload = {
        "user_id": str(sample_user_preference.user_id),
        "template_id": str(sample_template.id),
        "type": NotificationType.EMAIL.value,
        "content": "Hello, Test User!"
    }
    
    # Send the request
    response = client.post("/api/v1/notifications/send", json=payload)
    
    # Verify the response
    assert response.status_code == 202
    assert "notification_id" in response.json()
    assert "message" in response.json()
    assert "Notification queued for delivery" in response.json()["message"]


def test_send_notification_invalid_user_id(client, sample_template):
    """Test sending a notification with an invalid user ID."""
    # Prepare the request payload with an invalid user ID
    payload = {
        "user_id": "invalid",
        "template_id": str(sample_template.id),
        "type": NotificationType.EMAIL.value,
        "content": "Hello, Test User!"
    }
    
    # Send the request
    response = client.post("/api/v1/notifications/send", json=payload)
    
    # Verify the response
    assert response.status_code == 400
    assert "must be integers" in response.json()["detail"]


def test_send_notification_invalid_template_id(client, sample_user_preference):
    """Test sending a notification with an invalid template ID."""
    # Prepare the request payload with an invalid template ID
    payload = {
        "user_id": str(sample_user_preference.user_id),
        "template_id": "invalid",
        "type": NotificationType.EMAIL.value,
        "content": "Hello, Test User!"
    }
    
    # Send the request
    response = client.post("/api/v1/notifications/send", json=payload)
    
    # Verify the response
    assert response.status_code == 400
    assert "must be integers" in response.json()["detail"]


def test_send_notification_disabled_channel(client, sample_template, user_preference_repo):
    """Test sending a notification to a disabled channel."""
    # Create a user preference with email disabled
    user_id = 999
    preference = user_preference_repo.create_or_update(user_id, {"email_enabled": False})
    
    # Prepare the request payload
    payload = {
        "user_id": str(user_id),
        "template_id": str(sample_template.id),
        "type": NotificationType.EMAIL.value,
        "content": "Hello, Test User!"
    }
    
    # Send the request
    response = client.post("/api/v1/notifications/send", json=payload)
    
    # Verify the response
    assert response.status_code == 400
    assert "User has disabled email notifications" in response.json()["detail"]


def test_get_notification(client, sample_notification):
    """Test getting a notification by ID."""
    # Send the request
    response = client.get(f"/api/v1/notifications/{sample_notification.id}")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["id"] == str(sample_notification.id)
    assert response.json()["user_id"] == str(sample_notification.user_id)
    assert response.json()["template_id"] == str(sample_notification.template_id)
    assert response.json()["type"] == sample_notification.type.value
    assert response.json()["status"] == sample_notification.status.value
    assert response.json()["content"] == sample_notification.content


def test_get_notification_not_found(client):
    """Test getting a notification that doesn't exist."""
    # Send the request with a non-existent ID
    response = client.get("/api/v1/notifications/999")
    
    # Verify the response
    assert response.status_code == 404
    assert "Notification not found" in response.json()["detail"]


def test_get_notification_invalid_id(client):
    """Test getting a notification with an invalid ID."""
    # Send the request with an invalid ID
    response = client.get("/api/v1/notifications/invalid")
    
    # Verify the response
    assert response.status_code == 400
    assert "`id` must be an integer" in response.json()["detail"]


def test_list_user_notifications(client, sample_notification):
    """Test listing notifications for a user."""
    # Send the request
    response = client.get(f"/api/v1/notifications/user/{sample_notification.user_id}")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["id"] == str(sample_notification.id)
    assert response.json()["items"][0]["user_id"] == str(sample_notification.user_id)


def test_list_user_notifications_empty(client):
    """Test listing notifications for a user with no notifications."""
    # Send the request with a user ID that has no notifications
    response = client.get("/api/v1/notifications/user/999")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert len(response.json()["items"]) == 0


def test_list_user_notifications_invalid_id(client):
    """Test listing notifications for a user with an invalid ID."""
    # Send the request with an invalid user ID
    response = client.get("/api/v1/notifications/user/invalid")
    
    # Verify the response
    assert response.status_code == 400
    assert "`user_id` must be an integer" in response.json()["detail"]


def test_update_notification_status(client, sample_notification):
    """Test updating a notification's status."""
    # Prepare the request payload
    payload = {
        "status": NotificationStatus.SENT.value
    }
    
    # Send the request
    response = client.put(f"/api/v1/notifications/{sample_notification.id}/status", json=payload)
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["notification_id"] == str(sample_notification.id)
    assert "Notification status updated" in response.json()["message"]
    
    # Verify the notification status was updated
    updated_response = client.get(f"/api/v1/notifications/{sample_notification.id}")
    assert updated_response.json()["status"] == NotificationStatus.SENT.value


def test_update_notification_status_not_found(client):
    """Test updating a notification that doesn't exist."""
    # Prepare the request payload
    payload = {
        "status": NotificationStatus.SENT.value
    }
    
    # Send the request with a non-existent ID
    response = client.put("/api/v1/notifications/999/status", json=payload)
    
    # Verify the response
    assert response.status_code == 404
    assert "Notification not found" in response.json()["detail"]


def test_update_notification_status_invalid_id(client):
    """Test updating a notification with an invalid ID."""
    # Prepare the request payload
    payload = {
        "status": NotificationStatus.SENT.value
    }
    
    # Send the request with an invalid ID
    response = client.put("/api/v1/notifications/invalid/status", json=payload)
    
    # Verify the response
    assert response.status_code == 400
    assert "`id` must be an integer" in response.json()["detail"]