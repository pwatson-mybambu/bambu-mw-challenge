"""Unit tests for the repository implementations.

This module contains unit tests for the repository implementations.
"""
pytest_plugins = ["tests.fixtures"]

import pytest

from core.models import NotificationLog, NotificationTemplate, UserPreference
from core.repositories import (
    NotificationLogRepository,
    NotificationTemplateRepository,
    UserPreferenceRepository,
)

# Run once under asyncio (no trio duplication)
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class TestNotificationTemplateRepository:
    """Tests for the NotificationTemplateRepository."""

    async def test_get_by_id(self, template_repository, sample_templates):
        """Get a template by ID."""
        template = await template_repository.get_by_id(1)
        assert template is not None
        assert template.id == 1
        assert template.name == "Welcome Email"
        assert template.type == "email"

    async def test_get_all(self, template_repository, sample_templates):
        """Get all templates."""
        templates = await template_repository.get_all()
        # Make ordering deterministic for assertions
        templates = sorted(templates, key=lambda t: t.id)

        assert len(templates) == 3
        assert templates[0].name == "Welcome Email"
        assert templates[1].name == "Order Confirmation"
        assert templates[2].name == "Password Reset"

    async def test_create(self, template_repository):
        """Create a template."""
        template = NotificationTemplate(
            name="Test Template",
            subject="Test Subject",
            body="Test Body",
            type="email",
            variables={"test": "string"},
        )
        created_template = await template_repository.create(template)

        assert created_template.id is not None
        assert created_template.name == "Test Template"
        assert created_template.subject == "Test Subject"
        assert created_template.body == "Test Body"
        assert created_template.type == "email"
        assert created_template.variables == {"test": "string"}

    async def test_update(self, template_repository, sample_templates):
        """Update a template."""
        updated_template = await template_repository.update(
            1, {"subject": "Updated Subject", "body": "Updated Body"}
        )

        assert updated_template is not None
        assert updated_template.id == 1
        assert updated_template.subject == "Updated Subject"
        assert updated_template.body == "Updated Body"

        template = await template_repository.get_by_id(1)
        assert template.subject == "Updated Subject"
        assert template.body == "Updated Body"

    async def test_delete(self, template_repository, sample_templates):
        """Delete a template."""
        result = await template_repository.delete(1)
        assert result is True

        template = await template_repository.get_by_id(1)
        assert template is None

    async def test_get_by_name(self, template_repository, sample_templates):
        """Get a template by name."""
        template = await template_repository.get_by_name("Welcome Email")

        assert template is not None
        assert template.id == 1
        assert template.name == "Welcome Email"
        assert template.type == "email"


class TestNotificationLogRepository:
    """Tests for the NotificationLogRepository."""

    async def test_get_by_id(self, notification_repository, sample_notifications):
        """Get a notification by ID."""
        notification = await notification_repository.get_by_id(1)

        assert notification is not None
        assert notification.id == 1
        assert notification.user_id == 101
        assert notification.status == "sent"

    async def test_get_all(self, notification_repository, sample_notifications):
        """Get all notifications."""
        notifications = await notification_repository.get_all()
        notifications = sorted(notifications, key=lambda n: n.id)

        assert len(notifications) == 3
        assert notifications[0].user_id == 101
        assert notifications[1].user_id == 101
        assert notifications[2].user_id == 102

    async def test_create(self, notification_repository, sample_templates):
        """Create a notification.

        Depend on sample_templates so template_id=1 exists (FK safety).
        """
        notification = NotificationLog(
            user_id=103,
            template_id=1,
            type="email",
            status="pending",
            content="Test Content",
        )

        created_notification = await notification_repository.create(notification)

        assert created_notification.id is not None
        assert created_notification.user_id == 103
        assert created_notification.template_id == 1
        assert created_notification.type == "email"
        assert created_notification.status == "pending"
        assert created_notification.content == "Test Content"

    async def test_update(self, notification_repository, sample_notifications):
        """Update a notification."""
        updated_notification = await notification_repository.update(
            1, {"status": "failed", "error_message": "Test Error"}
        )

        assert updated_notification is not None
        assert updated_notification.id == 1
        assert updated_notification.status == "failed"
        assert updated_notification.error_message == "Test Error"

        notification = await notification_repository.get_by_id(1)
        assert notification.status == "failed"
        assert notification.error_message == "Test Error"

    async def test_get_by_user_id(self, notification_repository, sample_notifications):
        """Get notifications by user ID."""
        notifications = await notification_repository.get_by_user_id(101)
        notifications = sorted(notifications, key=lambda n: n.id)

        assert len(notifications) == 2
        assert notifications[0].user_id == 101
        assert notifications[1].user_id == 101

        notifications = await notification_repository.get_by_user_id(102)
        assert len(notifications) == 1
        assert notifications[0].user_id == 102


class TestUserPreferenceRepository:
    """Tests for the UserPreferenceRepository."""

    async def test_get_by_id(self, preference_repository, sample_preferences):
        """Get a preference by ID."""
        preference = await preference_repository.get_by_id(1)

        assert preference is not None
        assert preference.id == 1
        assert preference.user_id == 101
        assert preference.email_enabled is True
        assert preference.sms_enabled is True
        assert preference.push_enabled is False

    async def test_get_all(self, preference_repository, sample_preferences):
        """Get all preferences."""
        preferences = await preference_repository.get_all()
        preferences = sorted(preferences, key=lambda p: p.id)

        assert len(preferences) == 2
        assert preferences[0].user_id == 101
        assert preferences[1].user_id == 102

    async def test_create(self, preference_repository):
        """Create a preference."""
        preference = UserPreference(
            user_id=103,
            email_enabled=True,
            sms_enabled=False,
            push_enabled=True,
        )

        created_preference = await preference_repository.create(preference)

        assert created_preference.id is not None
        assert created_preference.user_id == 103
        assert created_preference.email_enabled is True
        assert created_preference.sms_enabled is False
        assert created_preference.push_enabled is True

    async def test_update(self, preference_repository, sample_preferences):
        """Update a preference."""
        updated_preference = await preference_repository.update(
            1, {"email_enabled": False, "push_enabled": True}
        )

        assert updated_preference is not None
        assert updated_preference.id == 1
        assert updated_preference.email_enabled is False
        assert updated_preference.push_enabled is True

        preference = await preference_repository.get_by_id(1)
        assert preference.email_enabled is False
        assert preference.push_enabled is True

    async def test_get_by_user_id(self, preference_repository, sample_preferences):
        """Get preferences by user ID."""
        preference = await preference_repository.get_by_user_id(101)

        assert preference is not None
        assert preference.user_id == 101
        assert preference.email_enabled is True
        assert preference.sms_enabled is True
        assert preference.push_enabled is False

        preference = await preference_repository.get_by_user_id(102)

        assert preference is not None
        assert preference.user_id == 102
        assert preference.email_enabled is True
        assert preference.sms_enabled is False
        assert preference.push_enabled is True

    async def test_create_or_update_existing(
        self, preference_repository, sample_preferences
    ):
        """Create or update an existing preference."""
        preference = await preference_repository.create_or_update(
            101, {"email_enabled": False, "push_enabled": True}
        )

        assert preference is not None
        assert preference.user_id == 101
        assert preference.email_enabled is False
        assert preference.sms_enabled is True
        assert preference.push_enabled is True

        preference = await preference_repository.get_by_user_id(101)
        assert preference.email_enabled is False
        assert preference.push_enabled is True

    async def test_create_or_update_new(self, preference_repository):
        """Create or update a new preference."""
        preference = await preference_repository.create_or_update(
            103, {"email_enabled": True, "sms_enabled": False, "push_enabled": True}
        )

        assert preference is not None
        assert preference.user_id == 103
        assert preference.email_enabled is True
        assert preference.sms_enabled is False
        assert preference.push_enabled is True

        preference = await preference_repository.get_by_user_id(103)
        assert preference is not None
        assert preference.user_id == 103
        assert preference.email_enabled is True
        assert preference.sms_enabled is False
        assert preference.push_enabled is True
