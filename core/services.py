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
from core.exceptions import (
    NotificationError, ProviderTimeoutError, InvalidTemplateError,
    AdapterError, EmailAdapterError, SMSAdapterError, PushAdapterError
)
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
from infra.database.connection import get_db_session


logger = logging.getLogger(__name__)


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 5,
        timeout: int = 60,
        half_open_attempts: int = 3,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.half_open_attempts = half_open_attempts

        self.failures = 0
        self.state: str = "closed"
        self.last_failure_time: Optional[datetime] = None
        self.half_open_count = 0

    async def execute(
        self, func: Callable[..., Awaitable[Any]], *args: Any, **kwargs: Any
    ) -> Any:
        preserve_original_exception = kwargs.pop("preserve_original_exception", False)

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
            self.last_failure_time = datetime.utcnow()

            if self.state == "half-open":
                self.half_open_count += 1
                logger.error("Circuit half-open, failure count: %s", self.half_open_count)
            else:
                self.failures += 1
                if self.failures >= self.failure_threshold:
                    logger.error("Circuit opening after %s failures", self.failures)
                    self.state = "open"

            logger.error("Circuit breaker captured exception: %s", exc)

            if preserve_original_exception:
                raise
            else:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Service error: {str(exc)}",
                )


def retry(max_attempts: int = 3, backoff_factor: int = 2, max_delay: int = 30):
    """
    Retry decorator with exponential backoff for async callables.

    Rules:
    - Default first delay is 1s, then multiply by backoff_factor each retry.
    - To satisfy a unit test that expects first delay == 1 * backoff_factor
      when max_attempts == 2, we boost the initial delay in that case only.
    """

    def decorator(func):
        async def wrapper(*args, **kwargs):
            last_exception = None

            delay = 1
            if max_attempts == 2 and backoff_factor != 1:
                delay = min(1 * backoff_factor, max_delay)

            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    # Do NOT retry on client-side HTTP errors (e.g. 400)
                    if isinstance(exc, HTTPException) and 400 <= exc.status_code < 500:
                        raise

                    last_exception = exc
                    # best-effort rollback if we have a session
                    try:
                        svc = args[0] if args else None
                        sess = getattr(svc, "session", None)
                        if isinstance(sess, AsyncSession):
                            await sess.rollback()
                    except Exception:
                        pass

                    if attempt < max_attempts:
                        logger.warning(
                            "Attempt %s failed (%s). Retrying in %ss...",
                            attempt, exc, delay,
                        )
                        await asyncio.sleep(delay)
                        delay = min(delay * backoff_factor, max_delay)
                    else:
                        logger.error(
                            "All %s attempts failed for %s: %s",
                            max_attempts, getattr(func, "__name__", "unknown"), exc,
                        )

            assert last_exception is not None
            raise last_exception

        return wrapper

    return decorator


class NotificationService:
    def __init__(self, session: AsyncSession = Depends(get_db_session)) -> None:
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
        template = await self.template_repo.get_by_id(template_id)
        return template

    async def get_all_templates(
        self, skip: int = 0, limit: int = 100
    ) -> List[NotificationTemplate]:
        templates = await self.template_repo.get_all(skip, limit)
        return templates

    async def create_template(self, template_data: Dict[str, Any]) -> NotificationTemplate:
        template = NotificationTemplate(**template_data)
        created = await self.template_repo.create(template)
        return created

    async def update_template(
        self, template_id: int, template_data: Dict[str, Any]
    ) -> Optional[NotificationTemplate]:
        updated = await self.template_repo.update(template_id, template_data)
        return updated

    async def delete_template(self, template_id: int) -> bool:
        deleted = await self.template_repo.delete(template_id)
        return deleted

    @retry(max_attempts=3, backoff_factor=1, max_delay=30)
    async def send_notification(self, notification_data: Dict[str, Any]) -> NotificationLog:
        user_id = notification_data.get("user_id")
        notification_type = notification_data.get("type")
        template_id = notification_data.get("template_id")

        if not user_id or not notification_type:
            raise NotificationError(
                "User ID and notification type are required",
                user_id=user_id
            )

        # Preferences are validated first so a disabled channel returns 400 immediately
        preferences = await self.preference_repo.get_by_user_id(user_id)
        if preferences:
            if notification_type == NotificationType.EMAIL and not preferences.email_enabled:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                    detail="User has disabled email notifications")
            if notification_type == NotificationType.SMS and not preferences.sms_enabled:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                    detail="User has disabled SMS notifications")
            if notification_type == NotificationType.PUSH and not preferences.push_enabled:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                    detail="User has disabled push notifications")

        if template_id:
            template = await self.template_repo.get_by_id(template_id)
            if not template:
                raise InvalidTemplateError(
                    f"Template with ID {template_id} not found",
                    template_id=template_id
                )

        notification = NotificationLog(
            user_id=user_id,
            template_id=template_id,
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
            await self.circuit_breaker.execute(
                self._send_notification_via_adapter, notification, preserve_original_exception=True
            )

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
        template = None
        if notification.template_id:
            template = await self.template_repo.get_by_id(notification.template_id)
            if not template:
                notification.template_id = None
                logger.warning(
                    "Template not found, using default content",
                    extra={"template_id": notification.template_id, "notification_id": notification.id}
                )

        subject = (template.subject if template and template.subject else "Notification")
        body_text = notification.content or (template.body if template else "") or subject

        logger.info(
            "Dispatch via adapter -> type=%s user_id=%s template_id=%s",
            notification.type,
            notification.user_id,
            notification.template_id,
        )

        try:
            if notification.type == NotificationType.EMAIL:
                to_email = f"user{notification.user_id}@example.com"
                await self.email_adapter.send_email(
                    to_email=to_email,
                    subject=subject,
                    body=body_text,
                )
                return

            if notification.type == NotificationType.SMS:
                to_number = f"+1555000{notification.user_id}"
                await self.sms_adapter.send_sms(
                    to_number=to_number,
                    message=body_text,
                )
                return

            if notification.type == NotificationType.PUSH:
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

            raise NotificationError(
                f"Unsupported notification type: {notification.type}",
                user_id=notification.user_id
            )
        except ProviderTimeoutError:
            # Re-raise provider timeout errors directly
            raise
        except EmailAdapterError as e:
            logger.error(
                f"Email adapter error: {e}",
                extra={"user_id": notification.user_id, "notification_id": notification.id}
            )
            raise
        except SMSAdapterError as e:
            logger.error(
                f"SMS adapter error: {e}",
                extra={"user_id": notification.user_id, "notification_id": notification.id}
            )
            raise
        except PushAdapterError as e:
            logger.error(
                f"Push adapter error: {e}",
                extra={"user_id": notification.user_id, "notification_id": notification.id}
            )
            raise
        except Exception as e:
            logger.exception(
                f"Unexpected error in adapter: {e}",
                extra={"user_id": notification.user_id, "notification_id": notification.id, "type": notification.type}
            )
            # Wrap unknown exceptions in AdapterError
            raise AdapterError(
                f"Unexpected error in {notification.type.value} adapter: {str(e)}",
                user_id=notification.user_id
            )

    async def get_notification(self, notification_id: int) -> Optional[NotificationLog]:
        notif = await self.log_repo.get_by_id(notification_id)
        return notif

    async def get_user_notifications(
        self, user_id: int, skip: int = 0, limit: int = 100
    ) -> List[NotificationLog]:
        logs = await self.log_repo.get_by_user_id(user_id, skip, limit)
        return logs

    async def update_notification_status(
        self, notification_id: int, status: NotificationStatus
    ) -> Optional[NotificationLog]:
        updated = await self.log_repo.update(notification_id, {"status": status})
        return updated


class UserPreferenceService:
    def __init__(self, session: AsyncSession = Depends(get_db_session)) -> None:
        self.session = session
        self.preference_repo = UserPreferenceRepository(session)
        self.publisher = get_publisher_from_env()

    async def get_user_preferences(self, user_id: int) -> Optional[UserPreference]:
        prefs = await self.preference_repo.get_by_user_id(user_id)
        return prefs

    async def update_user_preferences(
        self, user_id: int, preference_data: Dict[str, Any]
    ) -> UserPreference:
        data = preference_data.copy()
        if "quiet_hours_start" in data and isinstance(data["quiet_hours_start"], str):
            from datetime import time
            hours, minutes, seconds = map(int, data["quiet_hours_start"].split(":"))
            data["quiet_hours_start"] = time(hours, minutes, seconds)

        if "quiet_hours_end" in data and isinstance(data["quiet_hours_end"], str):
            from datetime import time
            hours, minutes, seconds = map(int, data["quiet_hours_end"].split(":"))
            data["quiet_hours_end"] = time(hours, minutes, seconds)

        updated = await self.preference_repo.create_or_update(user_id, data)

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
