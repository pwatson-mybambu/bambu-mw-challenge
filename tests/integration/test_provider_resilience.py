"""
Integration tests for provider resilience features (retry, circuit breaker, etc.).
"""

import pytest
from unittest.mock import AsyncMock, patch
import asyncio
from datetime import datetime, timedelta

from core.exceptions import AdapterError
from core.models import NotificationLog, NotificationType, NotificationStatus
from core.services import NotificationService, CircuitBreaker, retry


class TestProviderRetry:
    """Tests for the retry mechanism with notification providers."""

    @pytest.mark.asyncio
    async def test_retry_success_after_failure(self, db_session, notification_template_repo, 
                                              notification_log_repo, user_preference_repo, 
                                              sample_template, sample_user_preference,
                                              mock_event_publisher):
        """Test that a notification is retried and succeeds after initial failure."""
        # Create a service with mocked dependencies
        service = NotificationService(db_session)
        service.template_repo = notification_template_repo
        service.log_repo = notification_log_repo
        service.preference_repo = user_preference_repo
        service.publisher = mock_event_publisher

        # Create a mock email adapter that fails once then succeeds
        email_adapter = AsyncMock()
        failure_called = False

        async def mock_send_email(*args, **kwargs):
            nonlocal failure_called
            if not failure_called:
                failure_called = True
                raise ConnectionError("Simulated connection error")
            return {"message_id": "test-id", "status": "sent"}

        email_adapter.send_email = mock_send_email
        service.email_adapter = email_adapter

        # Prepare notification data
        notification_data = {
            "user_id": sample_user_preference.user_id,
            "template_id": sample_template.id,
            "type": NotificationType.EMAIL,
            "content": "Test retry message"
        }

        # Send the notification (should retry and succeed)
        notification = await service.send_notification(notification_data)

        # Verify the notification was sent successfully after retry
        assert notification.status == NotificationStatus.SENT
        assert notification.sent_at is not None
        assert failure_called is True  # Ensure the first attempt failed

        # Verify events were published
        # There will be 4 events: notification.created, notification.failed (from first attempt), notification.created (retry), notification.sent
        assert len(mock_event_publisher.published_events) == 4
        assert mock_event_publisher.published_events[0]["routing_key"] == "notification.created"
        assert mock_event_publisher.published_events[-1]["routing_key"] == "notification.sent"

    @pytest.mark.asyncio
    async def test_retry_exhaustion(self, db_session, notification_template_repo, 
                                   notification_log_repo, user_preference_repo, 
                                   sample_template, sample_user_preference,
                                   mock_event_publisher):
        """Test that a notification fails after all retry attempts are exhausted."""
        # Create a service with mocked dependencies
        service = NotificationService(db_session)
        service.template_repo = notification_template_repo
        service.log_repo = notification_log_repo
        service.preference_repo = user_preference_repo
        service.publisher = mock_event_publisher

        # Create a mock email adapter that always fails
        email_adapter = AsyncMock()
        failure_count = 0

        async def mock_send_email(*args, **kwargs):
            nonlocal failure_count
            failure_count += 1
            raise ConnectionError(f"Simulated connection error {failure_count}")

        email_adapter.send_email = mock_send_email
        service.email_adapter = email_adapter

        # Prepare notification data
        notification_data = {
            "user_id": sample_user_preference.user_id,
            "template_id": sample_template.id,
            "type": NotificationType.EMAIL,
            "content": "Test retry exhaustion"
        }

        # Send the notification (should fail after retries)
        with pytest.raises(AdapterError):
            await service.send_notification(notification_data)

        # Verify multiple attempts were made (default is 3)
        assert failure_count == 3

        # Verify events were published
        # There will be 6 events: notification.created, notification.failed (from first attempt),
        # notification.created (retry 1), notification.failed (retry 1),
        # notification.created (retry 2), notification.failed (retry 2)
        assert len(mock_event_publisher.published_events) == 6
        assert mock_event_publisher.published_events[0]["routing_key"] == "notification.created"
        assert mock_event_publisher.published_events[-1]["routing_key"] == "notification.failed"

    @pytest.mark.asyncio
    async def test_retry_with_backoff(self, db_session):
        """Test that retry uses exponential backoff."""
        # Create a test function that tracks sleep times
        sleep_times = []

        # Create a simple counter to avoid recursion
        original_sleep = asyncio.sleep

        # Create a mock sleep function that records the delay
        async def mock_sleep(delay):
            sleep_times.append(delay)
            # Use a minimal delay to avoid actual waiting
            return await original_sleep(0.001)

        # Patch asyncio.sleep at the test level
        with patch('asyncio.sleep', mock_sleep):
            @retry(max_attempts=3, backoff_factor=2, max_delay=10)
            async def test_function():
                # Always fail to trigger all retries
                raise ValueError("Test failure")

            # Call the function (will raise after all retries)
            with pytest.raises(ValueError):
                await test_function()

        # Verify backoff was applied
        assert len(sleep_times) == 2  # 2 retries = 2 sleeps
        assert sleep_times[0] == 1  # First retry: 1 second
        assert sleep_times[1] == 2  # Second retry: 1 * 2 = 2 seconds


class TestCircuitBreaker:
    """Tests for the circuit breaker pattern with notification providers."""

    @pytest.mark.asyncio
    async def test_circuit_breaker_opens_after_failures(self, db_session, notification_template_repo, 
                                                       notification_log_repo, user_preference_repo, 
                                                       sample_template, sample_user_preference,
                                                       mock_event_publisher):
        """Test that the circuit breaker opens after consecutive failures."""
        # Create a service with mocked dependencies
        service = NotificationService(db_session)
        service.template_repo = notification_template_repo
        service.log_repo = notification_log_repo
        service.preference_repo = user_preference_repo
        service.publisher = mock_event_publisher

        # Create a custom circuit breaker with lower threshold
        service.circuit_breaker = CircuitBreaker(failure_threshold=2)

        # Create a mock email adapter that always fails
        email_adapter = AsyncMock()

        async def mock_send_email(*args, **kwargs):
            raise ConnectionError("Simulated connection error")

        email_adapter.send_email = mock_send_email
        service.email_adapter = email_adapter

        # Prepare notification data
        notification_data = {
            "user_id": sample_user_preference.user_id,
            "template_id": sample_template.id,
            "type": NotificationType.EMAIL,
            "content": "Test circuit breaker"
        }

        # Create a test notification
        test_notification = NotificationLog(
            user_id=notification_data["user_id"],
            template_id=notification_data["template_id"],
            type=notification_data["type"],
            content=notification_data["content"]
        )

        # First attempt - should fail but circuit remains closed
        with pytest.raises(Exception):
            await service.circuit_breaker.execute(service._send_notification_via_adapter, test_notification)

        assert service.circuit_breaker.state == "closed"
        assert service.circuit_breaker.failures == 1

        # Second attempt - should fail and open the circuit
        with pytest.raises(Exception):
            await service.circuit_breaker.execute(service._send_notification_via_adapter, test_notification)

        assert service.circuit_breaker.state == "open"
        assert service.circuit_breaker.failures == 2

        # Third attempt - circuit is open, should get service unavailable
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await service.circuit_breaker.execute(service._send_notification_via_adapter, test_notification)

        assert exc_info.value.status_code == 503
        assert "Service temporarily unavailable" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_circuit_breaker_half_open_after_timeout(self, db_session, notification_template_repo, 
                                                         sample_template):
        """Test that the circuit breaker transitions to half-open after timeout."""
        # Create a service with mocked dependencies
        service = NotificationService(db_session)
        service.template_repo = notification_template_repo

        # Create a custom circuit breaker with short timeout
        service.circuit_breaker = CircuitBreaker(failure_threshold=1, timeout=1)

        # Create a mock email adapter that fails then succeeds
        email_adapter = AsyncMock()
        success_called = False

        async def mock_send_email(*args, **kwargs):
            nonlocal success_called
            if not success_called:
                raise ConnectionError("Simulated connection error")
            success_called = True
            return {"message_id": "test-id", "status": "sent"}

        email_adapter.send_email = mock_send_email
        service.email_adapter = email_adapter

        # Create a test notification
        notification = NotificationLog(
            user_id=1,
            template_id=sample_template.id,
            type=NotificationType.EMAIL,
            content="Test circuit breaker timeout"
        )

        # First attempt - should fail and open the circuit
        with pytest.raises(Exception):
            await service.circuit_breaker.execute(service._send_notification_via_adapter, notification)

        assert service.circuit_breaker.state == "open"

        # Manually set the last failure time to be older than the timeout
        service.circuit_breaker.last_failure_time = datetime.utcnow() - timedelta(seconds=2)

        # Mock the email adapter to succeed now
        email_adapter.send_email = AsyncMock(return_value={"message_id": "test-id", "status": "sent"})

        # Next attempt - circuit should be half-open and allow the call
        await service.circuit_breaker.execute(service._send_notification_via_adapter, notification)

        # Verify the circuit is closed after success
        assert service.circuit_breaker.state == "closed"

        # Verify the email adapter was called
        email_adapter.send_email.assert_called_once()

    @pytest.mark.asyncio
    async def test_circuit_breaker_remains_open_after_half_open_failure(self, db_session, notification_template_repo, 
                                                                      sample_template):
        """Test that the circuit breaker remains open after a failure in half-open state."""
        # Create a service with mocked dependencies
        service = NotificationService(db_session)
        service.template_repo = notification_template_repo

        # Create a custom circuit breaker with short timeout
        service.circuit_breaker = CircuitBreaker(failure_threshold=1, timeout=1, half_open_attempts=1)

        # Create a mock email adapter that always fails
        email_adapter = AsyncMock()

        async def mock_send_email(*args, **kwargs):
            raise ConnectionError("Simulated connection error")

        email_adapter.send_email = mock_send_email
        service.email_adapter = email_adapter

        # Create a test notification
        notification = NotificationLog(
            user_id=1,
            template_id=sample_template.id,
            type=NotificationType.EMAIL,
            content="Test circuit breaker half-open failure"
        )

        # First attempt - should fail and open the circuit
        with pytest.raises(Exception):
            await service.circuit_breaker.execute(service._send_notification_via_adapter, notification)

        assert service.circuit_breaker.state == "open"

        # Manually set the last failure time to be older than the timeout
        service.circuit_breaker.last_failure_time = datetime.utcnow() - timedelta(seconds=2)

        # Next attempt - circuit should be half-open but fail again
        with pytest.raises(Exception):
            await service.circuit_breaker.execute(service._send_notification_via_adapter, notification)

        # Verify the circuit is half-open with one attempt
        assert service.circuit_breaker.state == "half-open"
        assert service.circuit_breaker.half_open_count == 1

        # Next attempt - should be rejected due to max half-open attempts
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await service.circuit_breaker.execute(service._send_notification_via_adapter, notification)

        assert exc_info.value.status_code == 503
        assert "Service temporarily unavailable" in exc_info.value.detail
