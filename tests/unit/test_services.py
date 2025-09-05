"""
Comprehensive unit tests for core.services.

Covers:
- CircuitBreaker (success, failure, open/half-open behavior)
- retry decorator (success first try, success after failures, exhaust attempts)
- NotificationService:
  * Template CRUD (with real repo fixtures)
  * send_notification success (publishing + SENT status)
  * send_notification user preference rejection (HTTP 400)
  * send_notification failures:
      - missing inputs (HTTP 400)
      - DB create failure (rollback and raises)
      - adapter/circuit failure (mark FAILED, publish, flush, then raise)
  * _send_notification_via_adapter (email/sms/push routing and args)
  * get_notification / get_user_notifications / update_notification_status
- UserPreferenceService basic ops
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from core.models import (
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
    NotificationType,
)
from core.services import CircuitBreaker, NotificationService, UserPreferenceService, retry


# Make fixtures from tests/fixtures available
pytest_plugins = ["tests.fixtures"]

# Run once under asyncio (avoid trio duplication)
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    """Force asyncio backend for anyio."""

    return "asyncio"


class TestCircuitBreaker:
    """Tests for the CircuitBreaker pattern."""

    async def test_execute_success(self) -> None:
        """Execute a function successfully."""
        circuit_breaker = CircuitBreaker()
        mock_func = AsyncMock(return_value="success")

        result = await circuit_breaker.execute(
            mock_func, "arg1", "arg2", kwarg1="value1"
        )

        assert result == "success"
        mock_func.assert_called_once_with("arg1", "arg2", kwarg1="value1")
        assert circuit_breaker.failures == 0
        assert circuit_breaker.state == "closed"

    async def test_execute_failure_transition_and_open(self) -> None:
        """Execute a function that fails repeatedly and opens the circuit."""
        circuit_breaker = CircuitBreaker(failure_threshold=2)
        mock_func = AsyncMock(side_effect=Exception("Test error"))

        # failure 1 -> still closed
        with pytest.raises(HTTPException) as excinfo:
            await circuit_breaker.execute(mock_func)
        assert excinfo.value.status_code == 500
        assert "Test error" in excinfo.value.detail
        assert circuit_breaker.failures == 1
        assert circuit_breaker.state == "closed"

        # failure 2 -> opens
        with pytest.raises(HTTPException) as excinfo:
            await circuit_breaker.execute(mock_func)
        assert excinfo.value.status_code == 500
        assert "Test error" in excinfo.value.detail
        assert circuit_breaker.failures == 2
        assert circuit_breaker.state == "open"

        # further calls while open -> 503
        with pytest.raises(HTTPException) as excinfo:
            await circuit_breaker.execute(mock_func)
        assert excinfo.value.status_code == 503
        assert "Service temporarily unavailable" in excinfo.value.detail


class TestRetryDecorator:
    """Tests for the retry decorator."""

    async def test_retry_success_first_attempt(self) -> None:
        """Succeed on the first attempt."""
        mock_func = AsyncMock(return_value="success")
        mock_func.__name__ = "mock_func"
        decorated_func = retry()(mock_func)

        result = await decorated_func("arg1", kwarg1="value1")

        assert result == "success"
        mock_func.assert_called_once_with("arg1", kwarg1="value1")

    async def test_retry_success_after_failures(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Succeed after a couple of failures."""
        # Avoid actual sleep
        monkeypatch.setattr("asyncio.sleep", AsyncMock(return_value=None))

        mock_func = AsyncMock(
            side_effect=[Exception("Attempt 1"), Exception("Attempt 2"), "success"]
        )
        mock_func.__name__ = "mock_func"
        decorated_func = retry(max_attempts=3, backoff_factor=0, max_delay=0)(mock_func)

        result = await decorated_func()

        assert result == "success"
        assert mock_func.call_count == 3

    async def test_retry_all_attempts_fail(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Exhaust all attempts and surface the last exception."""
        # Avoid actual sleep
        monkeypatch.setattr("asyncio.sleep", AsyncMock(return_value=None))

        mock_func = AsyncMock(side_effect=Exception("All attempts failed"))
        mock_func.__name__ = "mock_func"
        decorated_func = retry(max_attempts=2, backoff_factor=0, max_delay=0)(mock_func)

        with pytest.raises(Exception) as excinfo:
            await decorated_func()

        assert "All attempts failed" in str(excinfo.value)
        assert mock_func.call_count == 2


class TestNotificationService:
    """Tests for the NotificationService."""

    # ---------- Template CRUD (uses real repo fixtures) ----------

    async def test_get_template(self, template_repository, sample_templates) -> None:
        """Get a template by ID."""
        service = NotificationService(None)
        service.template_repo = template_repository

        template = await service.get_template(1)

        assert template is not None
        assert template.id == 1
        assert template.name == "Welcome Email"

    async def test_get_all_templates(self, template_repository, sample_templates) -> None:
        """Get all templates."""
        service = NotificationService(None)
        service.template_repo = template_repository

        templates = await service.get_all_templates()
        templates = sorted(templates, key=lambda t: t.id)

        assert len(templates) == 3
        assert templates[0].name == "Welcome Email"
        assert templates[1].name == "Order Confirmation"
        assert templates[2].name == "Password Reset"

    async def test_create_template(self, template_repository) -> None:
        """Create a template."""
        service = NotificationService(None)
        service.template_repo = template_repository

        template_data = {
            "name": "Test Template",
            "subject": "Test Subject",
            "body": "Test Body",
            "type": "email",
            "variables": {"test": "string"},
        }

        template = await service.create_template(template_data)

        assert template is not None
        assert template.name == "Test Template"
        assert template.subject == "Test Subject"
        assert template.body == "Test Body"
        assert template.type == "email"
        assert template.variables == {"test": "string"}

    async def test_update_template(self, template_repository, sample_templates) -> None:
        """Update a template."""
        service = NotificationService(None)
        service.template_repo = template_repository

        template_data = {
            "subject": "Updated Subject",
            "body": "Updated Body",
        }

        template = await service.update_template(1, template_data)

        assert template is not None
        assert template.id == 1
        assert template.subject == "Updated Subject"
        assert template.body == "Updated Body"

    async def test_delete_template(self, template_repository, sample_templates) -> None:
        """Delete a template."""
        service = NotificationService(None)
        service.template_repo = template_repository

        result = await service.delete_template(1)
        assert result is True

        template = await template_repository.get_by_id(1)
        assert template is None

    # ---------- send_notification success + preference checks ----------

    async def test_send_notification_success(
        self,
        notification_repository,
        preference_repository,
        sample_preferences,
        sample_templates,
    ) -> None:
        """Send a notification successfully."""
        service = NotificationService(None)
        service.log_repo = notification_repository
        service.preference_repo = preference_repository
        service.circuit_breaker = MagicMock()
        service.circuit_breaker.execute = AsyncMock()
        # stub publisher so .publish() is available
        service.publisher = MagicMock()
        service.publisher.publish = MagicMock()
        # IMPORTANT: let the service use the real DB session for flush/rollback
        service.session = notification_repository.session

        notification_data = {
            "user_id": 101,
            "template_id": 1,
            "type": NotificationType.EMAIL,  # Enum
            "content": "Test Content",
        }

        notification = await service.send_notification(notification_data)

        assert notification is not None
        assert notification.user_id == 101
        assert notification.template_id == 1
        assert notification.type in (NotificationType.EMAIL, NotificationType.EMAIL.value)
        assert notification.content == "Test Content"
        assert notification.status == NotificationStatus.SENT

        # Created + Sent events published
        events = [
            call.args[0] if call.args else call.kwargs.get("event")
            for call in service.publisher.publish.call_args_list  # type: ignore[attr-defined]
        ]
        assert "notification.created" in events
        assert "notification.sent" in events
        service.circuit_breaker.execute.assert_called_once()

    async def test_send_notification_user_disabled(
        self,
        notification_repository,
        preference_repository,
        sample_preferences,
        sample_templates,
    ) -> None:
        """Fail to send when user disabled that channel (push)."""
        service = NotificationService(None)
        service.log_repo = notification_repository
        service.preference_repo = preference_repository

        notification_data = {
            "user_id": 101,
            "template_id": 1,
            "type": NotificationType.PUSH,  # disabled in sample_preferences for user 101
            "content": "Test Content",
        }

        with pytest.raises(HTTPException) as excinfo:
            await service.send_notification(notification_data)

        assert excinfo.value.status_code == 400
        assert "User has disabled push notifications" in excinfo.value.detail

    # ---------- send_notification failure paths ----------

    async def test_send_notification_missing_inputs_returns_400(self) -> None:
        """send_notification should 400 when required keys are missing."""
        svc = NotificationService(None)
        svc.preference_repo = MagicMock()
        svc.preference_repo.get_by_user_id = AsyncMock(return_value=None)

        bad_payloads: list[Dict[str, Any]] = [
            {"template_id": 1, "type": NotificationType.EMAIL, "content": "x"},  # no user_id
            {"user_id": 1, "template_id": 1, "content": "x"},  # no type
        ]

        for data in bad_payloads:
            with pytest.raises(HTTPException) as excinfo:
                await svc.send_notification(data)
            assert excinfo.value.status_code == 400
            assert "User ID and notification type are required" in excinfo.value.detail

    async def test_send_notification_log_create_failure_rolls_back_and_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If initial log persistence fails, rollback should be awaited and the error surfaced."""
        monkeypatch.setattr("asyncio.sleep", AsyncMock(return_value=None))

        svc = NotificationService(None)
        # Stub repos + session + publisher
        svc.preference_repo = MagicMock()
        svc.preference_repo.get_by_user_id = AsyncMock(return_value=None)

        svc.log_repo = MagicMock()
        svc.log_repo.create = AsyncMock(side_effect=RuntimeError("db error on create"))
        svc.log_repo.update = AsyncMock()

        svc.session = MagicMock()
        svc.session.rollback = AsyncMock()
        svc.session.flush = AsyncMock()

        svc.circuit_breaker = MagicMock()
        svc.circuit_breaker.execute = AsyncMock()

        svc.publisher = MagicMock()
        svc.publisher.publish = MagicMock()

        payload = {
            "user_id": 42,
            "template_id": 1,
            "type": NotificationType.EMAIL,
            "content": "hello",
        }

        with pytest.raises(RuntimeError) as excinfo:
            await svc.send_notification(payload)

        assert "db error on create" in str(excinfo.value)
        assert svc.session.rollback.await_count >= 1  # type: ignore[attr-defined]
        svc.circuit_breaker.execute.assert_not_called()

    async def test_send_notification_adapter_failure_marks_failed_and_publishes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Adapter/circuit failure should set FAILED, publish 'notification.failed', flush, and raise after retries."""
        monkeypatch.setattr("asyncio.sleep", AsyncMock(return_value=None))

        svc = NotificationService(None)

        # No preferences enforced
        svc.preference_repo = MagicMock()
        svc.preference_repo.get_by_user_id = AsyncMock(return_value=None)

        # Create() should mimic DB identity set to allow publishing IDs
        async def _create_populate_id(n: NotificationLog) -> NotificationLog:
            n.id = (n.id or 0) + 1
            return n

        svc.log_repo = MagicMock()
        svc.log_repo.create = AsyncMock(side_effect=_create_populate_id)
        svc.log_repo.update = AsyncMock()

        svc.session = MagicMock()
        svc.session.rollback = AsyncMock()
        svc.session.flush = AsyncMock()

        svc.publisher = MagicMock()
        svc.publisher.publish = MagicMock()

        # Circuit fails (simulating adapter down)
        svc.circuit_breaker = MagicMock()
        svc.circuit_breaker.execute = AsyncMock(side_effect=RuntimeError("adapter down"))

        payload = {
            "user_id": 101,
            "template_id": 1,
            "type": NotificationType.EMAIL,
            "content": "Hello",
        }

        with pytest.raises(RuntimeError) as excinfo:
            await svc.send_notification(payload)

        assert "adapter down" in str(excinfo.value)

        # We should have published at least one "notification.failed" event
        events = [
            call.args[0] if call.args else call.kwargs.get("event")
            for call in svc.publisher.publish.call_args_list  # type: ignore[attr-defined]
        ]
        assert "notification.failed" in events

        # The service should have flushed updates for FAILED status
        assert svc.session.flush.await_count >= 1  # type: ignore[attr-defined]

    # ---------- _send_notification_via_adapter routing ----------

    @staticmethod
    def _service_with_adapter_stubs() -> NotificationService:
        """Build a NotificationService with adapters and template repo stubbed.

        Returns:
            NotificationService: Service with mocked adapters and repos.
        """
        svc = NotificationService(None)

        # Adapters
        svc.email_adapter = MagicMock()
        svc.email_adapter.send_email = AsyncMock()

        svc.sms_adapter = MagicMock()
        svc.sms_adapter.send_sms = AsyncMock()

        svc.push_adapter = MagicMock()
        svc.push_adapter.send_push = AsyncMock()

        # Template repo stub
        repo = MagicMock()
        repo.get_by_id = AsyncMock(return_value=None)
        svc.template_repo = repo

        return svc

    @staticmethod
    async def _set_template(
        svc: NotificationService,
        *,
        subject: Optional[str] = "Welcome",
        body: Optional[str] = "Hello from template.",
    ) -> int:
        """Configure service to return a fake template for ID=1.

        Args:
            svc: Service instance to mutate.
            subject: Template subject to use.
            body: Template body to use.

        Returns:
            int: The template id used.
        """
        tmpl = NotificationTemplate(
            name="T",
            subject=subject,
            body=body,
            type=NotificationType.EMAIL,
            variables={},
        )
        tmpl.id = 1  # mimic DB identity
        svc.template_repo.get_by_id = AsyncMock(return_value=tmpl)

        return 1

    async def test_adapter_email_uses_template_when_content_missing(self) -> None:
        """Email adapter should pick subject/body from template when content is absent."""
        svc = self._service_with_adapter_stubs()
        template_id = await self._set_template(
            svc, subject="Template Subject", body="Template Body"
        )

        n = NotificationLog(
            user_id=101,
            template_id=template_id,
            type=NotificationType.EMAIL,
            content=None,
        )

        await svc._send_notification_via_adapter(n)

        # Inspect awaited args
        call = svc.email_adapter.send_email.await_args  # type: ignore[attr-defined]
        assert call.kwargs["to_email"] == "user101@example.com"
        assert call.kwargs["subject"] == "Template Subject"
        assert call.kwargs["body"] == "Template Body"

    async def test_adapter_sms_uses_content_and_e164_derivation(self) -> None:
        """SMS adapter should derive the E.164-like number from user_id."""
        svc = self._service_with_adapter_stubs()

        n = NotificationLog(
            user_id=202,
            template_id=None,
            type=NotificationType.SMS,
            content="SMS hello",
        )

        await svc._send_notification_via_adapter(n)

        call = svc.sms_adapter.send_sms.await_args  # type: ignore[attr-defined]
        assert call.kwargs["to_number"] == "+1555000202"
        assert call.kwargs["message"] == "SMS hello"

    async def test_adapter_push_uses_template_subject_as_title(self) -> None:
        """Push adapter should use the template subject as notification title when present."""
        svc = self._service_with_adapter_stubs()
        template_id = await self._set_template(
            svc, subject="Push Title", body="Push Body"
        )

        n = NotificationLog(
            user_id=303,
            template_id=template_id,
            type=NotificationType.PUSH,
            content=None,
        )
        n.id = 999  # pretend persisted

        await svc._send_notification_via_adapter(n)

        call = svc.push_adapter.send_push.await_args  # type: ignore[attr-defined]
        assert call.kwargs["device_token"] == "device-303"
        assert call.kwargs["title"] == "Push Title"
        assert call.kwargs["body"] in ("Push Body", "Push Title")
        assert call.kwargs["data"]["user_id"] == 303
        assert call.kwargs["data"]["notification_id"] == 999

    async def test_adapter_unsupported_type_raises_http_400(self) -> None:
        """Unsupported types should raise an HTTP 400 (defensive guard)."""
        svc = self._service_with_adapter_stubs()

        # Force a weird type bypassing enum comparisons
        n = NotificationLog(  # type: ignore[arg-type]
            user_id=1, template_id=None, type="weird", content="..."
        )

        with pytest.raises(HTTPException) as excinfo:
            await svc._send_notification_via_adapter(n)

        assert excinfo.value.status_code == 400
        assert "Unsupported notification type" in excinfo.value.detail

    # ---------- Other basic read/update operations (real repos) ----------

    async def test_get_notification(self, notification_repository, sample_notifications) -> None:
        """Get a notification by ID."""
        service = NotificationService(None)
        service.log_repo = notification_repository

        notification = await service.get_notification(1)

        assert notification is not None
        assert notification.id == 1
        assert notification.user_id == 101
        # Stored as text in DB in fixtures
        assert notification.status == "sent"

    async def test_get_user_notifications(
        self, notification_repository, sample_notifications
    ) -> None:
        """Get notifications for a user."""
        service = NotificationService(None)
        service.log_repo = notification_repository

        notifications = await service.get_user_notifications(101)
        notifications = sorted(notifications, key=lambda n: n.id)

        assert len(notifications) == 2
        assert notifications[0].user_id == 101
        assert notifications[1].user_id == 101

    async def test_update_notification_status(
        self, notification_repository, sample_notifications
    ) -> None:
        """Update a notification status."""
        service = NotificationService(None)
        service.log_repo = notification_repository

        notification = await service.update_notification_status(
            1, NotificationStatus.FAILED
        )

        assert notification is not None
        assert notification.id == 1
        assert notification.status == NotificationStatus.FAILED


class TestUserPreferenceService:
    """Tests for the UserPreferenceService."""

    async def test_get_user_preferences(
        self, preference_repository, sample_preferences
    ) -> None:
        """Get user preferences."""
        service = UserPreferenceService(None)
        service.preference_repo = preference_repository

        preference = await service.get_user_preferences(101)

        assert preference is not None
        assert preference.user_id == 101
        assert preference.email_enabled is True
        assert preference.sms_enabled is True
        assert preference.push_enabled is False

    async def test_update_user_preferences(
        self, preference_repository, sample_preferences
    ) -> None:
        """Update user preferences."""
        service = UserPreferenceService(None)
        service.preference_repo = preference_repository

        preference_data = {
            "email_enabled": False,
            "push_enabled": True,
        }

        preference = await service.update_user_preferences(101, preference_data)

        assert preference is not None
        assert preference.user_id == 101
        assert preference.email_enabled is False
        assert preference.sms_enabled is True
        assert preference.push_enabled is True
