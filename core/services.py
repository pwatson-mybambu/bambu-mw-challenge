from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from events.publisher import get_publisher_from_env

from adapters.email import EmailAdapter
from adapters.sms import SMSAdapter
from adapters.push import PushAdapter
from core.models import (
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
    NotificationType,
    UserPreference,
)
from core.repositories import (
    NotificationLogRepository,
    NotificationTemplateRepository,
    UserPreferenceRepository,
)
from database.connection import get_db_session


logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Simple async Circuit Breaker to protect external calls."""

    def __init__(
        self,
        failure_threshold: int = 5,
        timeout: int = 60,
        half_open_attempts: int = 3,
    ) -> None:
        """Initialize the circuit breaker.

        Args:
            failure_threshold: Number of consecutive failures before opening the circuit.
            timeout: Seconds to keep the circuit open before trying half-open.
            half_open_attempts: Allowed trial calls in half-open state.
        """
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.half_open_attempts = half_open_attempts

        self.failures = 0
        self.state: str = "closed"  # closed | open | half-open
        self.last_failure_time: Optional[datetime] = None
        self.half_open_count = 0

    async def execute(
        self, func: Callable[..., Awaitable[Any]], *args: Any, **kwargs: Any
    ) -> Any:
        """Execute an async function with circuit breaker protection.

        Args:
            func: Async function to execute.
            *args: Positional args for the function.
            **kwargs: Keyword args for the function.

        Returns:
            Any: The function result.

        Raises:
            HTTPException: If the circuit is open or repeated failures occur.
        """
        if self.state == "open":
            if self.last_failure_time and (
                datetime.utcnow() - self.last_failure_time
            ).total_seconds() > self.timeout:
                logger.info("Circuit moving to half-open; allowing limited attempts")
                self.state = "half-open"
                self.half_open_count = 0
            else:
                logger.warning("Circuit open, rejecting request")

                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Service temporarily unavailable",
                )

        if self.state == "half-open" and self.half_open_count >= self.half_open_attempts:
            logger.warning("Circuit half-open, max attempts reached")

            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service temporarily unavailable",
            )

        try:
            result = await func(*args, **kwargs)

            if self.state == "half-open":
                logger.info("Circuit closing after successful probe")
                self.state = "closed"
                self.failures = 0
            elif self.state == "closed":
                self.failures = 0

            return result

        except Exception as exc:  # noqa: BLE001
            self.failures += 1
            self.last_failure_time = datetime.utcnow()

            if self.state == "half-open":
                self.half_open_count += 1

            if self.failures >= self.failure_threshold:
                logger.error("Circuit opening after %s failures", self.failures)
                self.state = "open"

            logger.error("Circuit breaker captured exception: %s", exc)

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Service error: {str(exc)}",
            )


def retry(max_attempts: int = 3, backoff_factor: int = 2, max_delay: int = 30):
    """Retry decorator with exponential backoff for async callables.

    Args:
        max_attempts: Maximum number of attempts.
        backoff_factor: Multiplier for delay after each failed attempt.
        max_delay: Maximum sleep delay in seconds.

    Returns:
        Callable: Decorator for async functions.
    """

    def decorator(func: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exception: Optional[Exception] = None
            delay = 1

            for attempt in range(1, max_attempts + 1):
                try:
                    result = await func(*args, **kwargs)

                    return result

                except Exception as exc:  # noqa: BLE001
                    last_exception = exc

                    try:
                        svc = args[0] if args else None
                        sess = getattr(svc, "session", None)
                        if isinstance(sess, AsyncSession):
                            await sess.rollback()
                    except Exception:
                        pass

                    if attempt < max_attempts:
                        delay = min(delay * backoff_factor, max_delay)
                        logger.warning(
                            "Attempt %s failed (%s). Retrying in %ss...",
                            attempt,
                            exc,
                            delay,
                        )
                        await asyncio.sleep(delay)
                    else:
                        logger.error(
                            "All %s attempts failed for %s: %s",
                            max_attempts,
                            func.__name__,
                            exc,
                        )

            assert last_exception is not None

            raise last_exception

        return wrapper

    return decorator


class NotificationService:
    """Service for notification operations."""

    def __init__(self, session: AsyncSession = Depends(get_db_session)) -> None:
        """Initialize the service with an async DB session.

        Args:
            session: Async SQLAlchemy session injected by FastAPI.
        """
        self.session = session
        self.template_repo = NotificationTemplateRepository(session)
        self.log_repo = NotificationLogRepository(session)
        self.preference_repo = UserPreferenceRepository(session)
        self.circuit_breaker = CircuitBreaker()
        self.publisher = get_publisher_from_env()
        self.email_adapter = EmailAdapter()
        self.sms_adapter = SMSAdapter()
        self.push_adapter = PushAdapter()

    async def get_template(self, template_id: int) -> Optional[NotificationTemplate]:
        """Get a notification template by ID.

        Args:
            template_id: Template ID.

        Returns:
            Optional[NotificationTemplate]: The template if found, else None.
        """
        template = await self.template_repo.get_by_id(template_id)

        return template

    async def get_all_templates(
        self, skip: int = 0, limit: int = 100
    ) -> List[NotificationTemplate]:
        """List templates with pagination.

        Args:
            skip: Items to skip.
            limit: Max items to return.

        Returns:
            List[NotificationTemplate]: Paginated list of templates.
        """
        templates = await self.template_repo.get_all(skip, limit)

        return templates

    async def create_template(self, template_data: Dict[str, Any]) -> NotificationTemplate:
        """Create a new notification template.

        Args:
            template_data: Fields for the template.

        Returns:
            NotificationTemplate: The created template.
        """
        template = NotificationTemplate(**template_data)
        created = await self.template_repo.create(template)

        return created

    async def update_template(
        self, template_id: int, template_data: Dict[str, Any]
    ) -> Optional[NotificationTemplate]:
        """Update a notification template.

        Args:
            template_id: Template ID.
            template_data: Partial fields to update.

        Returns:
            Optional[NotificationTemplate]: The updated template or None.
        """
        updated = await self.template_repo.update(template_id, template_data)

        return updated

    async def delete_template(self, template_id: int) -> bool:
        """Delete a notification template.

        Args:
            template_id: Template ID.

        Returns:
            bool: True if deleted, False otherwise.
        """
        deleted = await self.template_repo.delete(template_id)

        return deleted

    @retry(max_attempts=3, backoff_factor=2, max_delay=30)
    async def send_notification(self, notification_data: Dict[str, Any]) -> NotificationLog:
        """Validate preferences, create log, and send via adapter.

        Args:
            notification_data: Fields for the notification log.

        Returns:
            NotificationLog: The created and updated log row.

        Raises:
            HTTPException: If validation fails or send fails.
        """
        user_id = notification_data.get("user_id")
        notification_type = notification_data.get("type")

        if not user_id or not notification_type:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User ID and notification type are required",
            )

        # Enforce user preferences when present
        preferences = await self.preference_repo.get_by_user_id(user_id)
        if preferences:
            if notification_type == NotificationType.EMAIL and not preferences.email_enabled:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="User has disabled email notifications",
                )
            if notification_type == NotificationType.SMS and not preferences.sms_enabled:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="User has disabled SMS notifications",
                )
            if notification_type == NotificationType.PUSH and not preferences.push_enabled:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="User has disabled push notifications",
                )

        # Persist initial log in PENDING
        notification = NotificationLog(
            user_id=user_id,
            template_id=notification_data.get("template_id"),
            type=notification_type,
            content=notification_data.get("content"),
            status=NotificationStatus.PENDING,
        )
        try:
            await self.log_repo.create(notification)
        except Exception:
            await self.session.rollback()
            raise

        self.publisher.publish(
            "notification.created",
            {
                "notification_id": notification.id,
                "user_id": user_id,
                "type": notification.type.value,
            },
        )

        try:
            # Placeholder for adapter integration (email/sms/push)
            await self.circuit_breaker.execute(self._send_notification_via_adapter, notification)

            notification.status = NotificationStatus.SENT
            notification.sent_at = datetime.utcnow()

            self.publisher.publish(
                "notification.sent",
                {
                    "notification_id": notification.id,
                    "user_id": user_id,
                    "type": notification.type.value,
                    "sent_at": notification.sent_at.isoformat() if notification.sent_at else None,
                },
            )

            await self.session.flush()

        except Exception as exc:  # noqa: BLE001
            notification.status = NotificationStatus.FAILED
            notification.error_message = str(exc)

            self.publisher.publish(
                "notification.failed",
                {
                    "notification_id": notification.id,
                    "user_id": user_id,
                    "type": notification.type.value,
                    "error": notification.error_message,
                },
            )

            await self.session.flush()

            raise

        return notification

    async def _send_notification_via_adapter(self, notification: NotificationLog) -> None:
        """Send a notification via the appropriate adapter (simulated).

        Notes:
            - Uses template (if provided) to build subject/body.
            - Simulates recipient identifiers derived from `user_id`.
            - Relies on the async adapters (SMTP/Twilio/Firebase) you added.

        Args:
            notification: The NotificationLog instance to send.
        """
        # Try to load template (optional)
        template = None
        if notification.template_id:
            template = await self.template_repo.get_by_id(notification.template_id)

        subject = (template.subject if template and template.subject else "Notification")
        body_text = notification.content or (template.body if template else "") or subject

        logger.info(
            "Dispatch via adapter -> type=%s user_id=%s template_id=%s",
            notification.type,
            notification.user_id,
            notification.template_id,
        )

        if notification.type == NotificationType.EMAIL:
            # Simulated recipient email derived from user_id
            to_email = f"user{notification.user_id}@example.com"
            await self.email_adapter.send_email(
                to_email=to_email,
                subject=subject,
                body=body_text,
            )

            return

        if notification.type == NotificationType.SMS:
            # Simulated E.164 number derived from user_id (demo only)
            to_number = f"+1555000{notification.user_id}"
            await self.sms_adapter.send_sms(
                to_number=to_number,
                message=body_text,
            )

            return

        if notification.type == NotificationType.PUSH:
            # Simulated device token derived from user_id
            device_token = f"device-{notification.user_id}"
            await self.push_adapter.send_push(
                device_token=device_token,
                title=subject,
                body=body_text,
                data={
                    "user_id": notification.user_id,
                    "notification_id": notification.id,
                },
            )

            return

        # If we ever get here, the type is unsupported (shouldn't happen due to enums)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported notification type: {notification.type}",
        )


    async def get_notification(self, notification_id: int) -> Optional[NotificationLog]:
        """Get a notification by ID.

        Args:
            notification_id: Notification ID.

        Returns:
            Optional[NotificationLog]: The log if found, else None.
        """
        notif = await self.log_repo.get_by_id(notification_id)

        return notif

    async def get_user_notifications(
        self, user_id: int, skip: int = 0, limit: int = 100
    ) -> List[NotificationLog]:
        """Get notifications for a specific user.

        Args:
            user_id: The user ID.
            skip: Items to skip.
            limit: Max items to return.

        Returns:
            List[NotificationLog]: Paginated notifications for the user.
        """
        logs = await self.log_repo.get_by_user_id(user_id, skip, limit)

        return logs

    async def update_notification_status(
        self, notification_id: int, status: NotificationStatus
    ) -> Optional[NotificationLog]:
        """Update the status of a notification.

        Args:
            notification_id: Notification ID.
            status: New status.

        Returns:
            Optional[NotificationLog]: The updated row if exists, else None.
        """
        updated = await self.log_repo.update(notification_id, {"status": status})

        return updated


class UserPreferenceService:
    """Service for user preference operations."""

    def __init__(self, session: AsyncSession = Depends(get_db_session)) -> None:
        """Initialize the service with an async DB session.

        Args:
            session: Async SQLAlchemy session injected by FastAPI.
        """
        self.session = session
        self.preference_repo = UserPreferenceRepository(session)
        self.publisher = get_publisher_from_env()

    async def get_user_preferences(self, user_id: int) -> Optional[UserPreference]:
        """Get preferences for a specific user.

        Args:
            user_id: The user ID.

        Returns:
            Optional[UserPreference]: The preferences if found, else None.
        """
        prefs = await self.preference_repo.get_by_user_id(user_id)

        return prefs

    async def update_user_preferences(
        self, user_id: int, preference_data: Dict[str, Any]
    ) -> UserPreference:
        """Create or update preferences for a specific user.

        Args:
            user_id: The user ID.
            preference_data: Partial fields to update.

        Returns:
            UserPreference: The created or updated preferences row.
        """
        updated = await self.preference_repo.create_or_update(user_id, preference_data)

        self.publisher.publish(
            "preference.updated",
            {
                "user_id": user_id,
                "email_enabled": updated.email_enabled,
                "sms_enabled": updated.sms_enabled,
                "push_enabled": updated.push_enabled,
            },
        )

        return updated
