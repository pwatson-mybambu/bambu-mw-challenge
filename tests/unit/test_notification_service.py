"""
Unit tests for the NotificationService class.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
from fastapi import HTTPException

from core.models import NotificationLog, NotificationStatus, NotificationType
from core.services import NotificationService


@pytest.mark.asyncio
async def test_get_template(db_session, notification_template_repo, sample_template):
    """Test getting a template by ID."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Get the template
    template = await service.get_template(sample_template.id)

    # Verify the result
    assert template is not None
    assert template.id == sample_template.id
    assert template.name == sample_template.name


@pytest.mark.asyncio
async def test_get_all_templates(db_session, notification_template_repo, sample_template):
    """Test getting all templates."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Get all templates
    templates = await service.get_all_templates()

    # Verify the result
    assert len(templates) == 1
    assert templates[0].id == sample_template.id
    assert templates[0].name == sample_template.name


@pytest.mark.asyncio
async def test_create_template(db_session, notification_template_repo):
    """Test creating a template."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Create a template
    template_data = {
        "name": "new_template",
        "subject": "New Subject",
        "body": "Hello, {{name}}!",
        "type": NotificationType.EMAIL,
        "variables": {"name": "string"}
    }
    template = await service.create_template(template_data)

    # Verify the result
    assert template is not None
    assert template.name == template_data["name"]
    assert template.subject == template_data["subject"]
    assert template.body == template_data["body"]
    assert template.type == template_data["type"]
    assert template.variables == template_data["variables"]


@pytest.mark.asyncio
async def test_update_template(db_session, notification_template_repo, sample_template):
    """Test updating a template."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Update the template
    template_data = {
        "subject": "Updated Subject",
        "body": "Updated body"
    }
    template = await service.update_template(sample_template.id, template_data)

    # Verify the result
    assert template is not None
    assert template.id == sample_template.id
    assert template.subject == template_data["subject"]
    assert template.body == template_data["body"]
    assert template.name == sample_template.name  # Unchanged


@pytest.mark.asyncio
async def test_delete_template(db_session, notification_template_repo, sample_template):
    """Test deleting a template."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Delete the template
    result = await service.delete_template(sample_template.id)

    # Verify the result
    assert result is True

    # Verify the template is deleted
    template = await service.get_template(sample_template.id)
    assert template is None


@pytest.mark.asyncio
async def test_send_notification_success(db_session, notification_template_repo, notification_log_repo, 
                                         user_preference_repo, sample_template, sample_user_preference,
                                         mock_event_publisher):
    """Test sending a notification successfully."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo
    service.log_repo = notification_log_repo
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher

    # Mock the circuit breaker execute method
    service.circuit_breaker.execute = AsyncMock()
    service.circuit_breaker.execute.return_value = None

    # Mock the adapters
    service.email_adapter.send_email = AsyncMock()
    service.sms_adapter.send_sms = AsyncMock()
    service.push_adapter.send_push = AsyncMock()

    # Send a notification
    notification_data = {
        "user_id": sample_user_preference.user_id,
        "template_id": sample_template.id,
        "type": NotificationType.EMAIL,
        "content": "Hello, Test User!"
    }
    notification = await service.send_notification(notification_data)

    # Verify the result
    assert notification is not None
    assert notification.user_id == notification_data["user_id"]
    assert notification.template_id == notification_data["template_id"]
    assert notification.type == notification_data["type"]
    assert notification.content == notification_data["content"]
    assert notification.status == NotificationStatus.SENT
    assert notification.sent_at is not None

    # Verify the circuit breaker was called
    service.circuit_breaker.execute.assert_called_once()

    # Verify events were published
    assert len(mock_event_publisher.published_events) == 2
    assert mock_event_publisher.published_events[0]["routing_key"] == "notification.created"
    assert mock_event_publisher.published_events[1]["routing_key"] == "notification.sent"


@pytest.mark.asyncio
async def test_send_notification_failure(db_session, notification_template_repo, notification_log_repo, 
                                        user_preference_repo, sample_template, sample_user_preference,
                                        mock_event_publisher):
    """Test sending a notification with a failure."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo
    service.log_repo = notification_log_repo
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher

    # Mock the circuit breaker execute method to raise an exception
    service.circuit_breaker.execute = AsyncMock()
    service.circuit_breaker.execute.side_effect = ValueError("Test failure")

    # Send a notification
    notification_data = {
        "user_id": sample_user_preference.user_id,
        "template_id": sample_template.id,
        "type": NotificationType.EMAIL,
        "content": "Hello, Test User!"
    }

    # The send_notification method should raise the exception
    with pytest.raises(ValueError) as exc_info:
        await service.send_notification(notification_data)

    assert "Test failure" in str(exc_info.value)

    # Verify events were published
    # There will be 6 events: notification.created, notification.failed (from first attempt),
    # notification.created (retry 1), notification.failed (retry 1),
    # notification.created (retry 2), notification.failed (retry 2)
    assert len(mock_event_publisher.published_events) == 6
    assert mock_event_publisher.published_events[0]["routing_key"] == "notification.created"
    assert mock_event_publisher.published_events[-1]["routing_key"] == "notification.failed"


@pytest.mark.asyncio
async def test_send_notification_preference_disabled(
    db_session,
    notification_template_repo,
    notification_log_repo,
    user_preference_repo,
    sample_template,
    sample_user_preference,
    mock_event_publisher
):
    """Test sending a notification when user preferences have disabled that channel."""

    service = NotificationService(db_session)
    service.template_repo = notification_template_repo
    service.log_repo = notification_log_repo
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher

    await user_preference_repo.create_or_update(sample_user_preference.user_id, {"email_enabled": False})
    await db_session.commit()  # ensure visible

    with pytest.raises(HTTPException) as exc_info:
        await service.send_notification({
            "user_id": sample_user_preference.user_id,
            "template_id": sample_template.id,
            "type": NotificationType.EMAIL,
            "content": "Hello, Test User!"
        })

    assert exc_info.value.status_code == 400
    assert "disabled email" in str(exc_info.value.detail or "").lower()


@pytest.mark.asyncio
async def test_get_notification(db_session, notification_log_repo, sample_notification):
    """Test getting a notification by ID."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.log_repo = notification_log_repo

    # Get the notification
    notification = await service.get_notification(sample_notification.id)

    # Verify the result
    assert notification is not None
    assert notification.id == sample_notification.id
    assert notification.user_id == sample_notification.user_id
    assert notification.template_id == sample_notification.template_id
    assert notification.type == sample_notification.type


@pytest.mark.asyncio
async def test_get_user_notifications(db_session, notification_log_repo, sample_notification):
    """Test getting notifications for a user."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.log_repo = notification_log_repo

    # Get the user's notifications
    notifications = await service.get_user_notifications(sample_notification.user_id)

    # Verify the result
    assert len(notifications) == 1
    assert notifications[0].id == sample_notification.id
    assert notifications[0].user_id == sample_notification.user_id


@pytest.mark.asyncio
async def test_update_notification_status(db_session, notification_log_repo, sample_notification):
    """Test updating a notification's status."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.log_repo = notification_log_repo

    # Update the notification status
    notification = await service.update_notification_status(sample_notification.id, NotificationStatus.SENT)

    # Verify the result
    assert notification is not None
    assert notification.id == sample_notification.id
    assert notification.status == NotificationStatus.SENT


@pytest.mark.asyncio
async def test_send_notification_via_email_adapter(db_session, notification_template_repo, sample_template):
    """Test sending a notification via the email adapter."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Mock the email adapter
    service.email_adapter.send_email = AsyncMock()

    # Create a notification
    notification = NotificationLog(
        id=1,
        user_id=1,
        template_id=sample_template.id,
        type=NotificationType.EMAIL,
        status=NotificationStatus.PENDING,
        content="Hello, Test User!"
    )

    # Send the notification
    await service._send_notification_via_adapter(notification)

    # Verify the email adapter was called
    service.email_adapter.send_email.assert_called_once()
    call_args = service.email_adapter.send_email.call_args[1]
    assert call_args["to_email"] == "user1@example.com"
    assert call_args["subject"] == sample_template.subject
    assert call_args["body"] == notification.content


@pytest.mark.asyncio
async def test_send_notification_via_sms_adapter(db_session, notification_template_repo, sample_template):
    """Test sending a notification via the SMS adapter."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Mock the SMS adapter
    service.sms_adapter.send_sms = AsyncMock()

    # Create a notification
    notification = NotificationLog(
        id=1,
        user_id=1,
        template_id=sample_template.id,
        type=NotificationType.SMS,
        status=NotificationStatus.PENDING,
        content="Hello, Test User!"
    )

    # Send the notification
    await service._send_notification_via_adapter(notification)

    # Verify the SMS adapter was called
    service.sms_adapter.send_sms.assert_called_once()
    call_args = service.sms_adapter.send_sms.call_args[1]
    assert call_args["to_number"] == "+15550001"
    assert call_args["message"] == notification.content


@pytest.mark.asyncio
async def test_send_notification_via_push_adapter(db_session, notification_template_repo, sample_template):
    """Test sending a notification via the push adapter."""
    # Create a service with mocked dependencies
    service = NotificationService(db_session)
    service.template_repo = notification_template_repo

    # Mock the push adapter
    service.push_adapter.send_push = AsyncMock()

    # Create a notification
    notification = NotificationLog(
        id=1,
        user_id=1,
        template_id=sample_template.id,
        type=NotificationType.PUSH,
        status=NotificationStatus.PENDING,
        content="Hello, Test User!"
    )

    # Send the notification
    await service._send_notification_via_adapter(notification)

    # Verify the push adapter was called
    service.push_adapter.send_push.assert_called_once()
    call_args = service.push_adapter.send_push.call_args[1]
    assert call_args["device_token"] == "device-1"
    assert call_args["title"] == sample_template.subject
    assert call_args["body"] == notification.content
    assert call_args["data"]["user_id"] == notification.user_id
    assert call_args["data"]["notification_id"] == notification.id
