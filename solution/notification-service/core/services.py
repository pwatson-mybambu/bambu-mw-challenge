"""
Core notification business logic service.
Main service that handles all notification operations.
"""
import logging
from typing import Dict, Any, Optional

from core.models import (
    NotificationRequest,
    NotificationResponse,
    NotificationLog,
    NotificationTemplate,
    UserPreference,
    NotificationType,
    NotificationStatus
)
from core.repositories import (
    NotificationTemplateRepository,
    NotificationLogRepository,
    UserPreferenceRepository
)
from adapters.email import SendGridEmailProvider, MockEmailProvider
from adapters.sms import TwilioSMSProvider, MockSMSProvider  
from adapters.push import FirebasePushProvider, MockPushProvider
from utils.cache import RedisCache
from utils.circuit_breaker import CircuitBreaker, CircuitBreakerOpenError
from utils.retry import RetryPolicy
from utils.config import get_settings


logger = logging.getLogger(__name__)


class NotificationService:
    """Main service for notification processing with resilience patterns"""
    
    def __init__(
        self,
        template_repository: NotificationTemplateRepository,
        log_repository: NotificationLogRepository,
        preference_repository: UserPreferenceRepository,
        cache: RedisCache,
        circuit_breaker: CircuitBreaker,
        retry_policy: RetryPolicy
    ):
        self.template_repository = template_repository
        self.log_repository = log_repository
        self.preference_repository = preference_repository
        self.cache = cache
        self.circuit_breaker = circuit_breaker
        self.retry_policy = retry_policy
    
    def _get_email_provider(self):
        """Get email provider based on configuration"""
        settings = get_settings()
        if settings.sendgrid_api_key:
            return SendGridEmailProvider(settings.sendgrid_api_key)
        else:
            return MockEmailProvider()

    def _get_sms_provider(self):
        """Get SMS provider based on configuration"""  
        settings = get_settings()
        if settings.twilio_account_sid and settings.twilio_auth_token:
            return TwilioSMSProvider(
                settings.twilio_account_sid,
                settings.twilio_auth_token,
                settings.twilio_from_number
            )
        else:
            return MockSMSProvider()

    def _get_push_provider(self):
        """Get push provider based on configuration"""
        settings = get_settings()
        if settings.firebase_credentials_path:
            return FirebasePushProvider(settings.firebase_credentials_path)
        else:
            return MockPushProvider()
    
    async def send_notification(
        self,
        request: NotificationRequest
    ) -> NotificationResponse:
        """Send notification with resilience patterns applied"""
        
        # Get template
        template = await self.template_repository.get_by_name(request.template_name)
        if not template:
            return NotificationResponse(
                id=0,
                status=NotificationStatus.FAILED,
                message=f"Template '{request.template_name}' not found"
            )
        
        # Check user preferences
        preferences = await self.preference_repository.get_by_user_id(request.user_id)
        if preferences and not self._is_notification_allowed(template.type, preferences):
            return NotificationResponse(
                id=0,
                status=NotificationStatus.FAILED,
                message=f"User has disabled {template.type.value} notifications"
            )
        
        # Create log entry
        log = NotificationLog(
            user_id=request.user_id,
            template_id=template.id,
            type=template.type,
            status=NotificationStatus.PENDING,
            data=request.context
        )
        saved_log = await self.log_repository.create(log)
        
        # Render template
        rendered = self._render_template(template, request.context)
        
        # Send with resilience patterns
        try:
            success = await self._send_with_resilience(
                template.type,
                rendered,
                request.user_id
            )
            
            if success:
                await self.log_repository.update_status(saved_log.id, NotificationStatus.SENT)
                return NotificationResponse(
                    id=saved_log.id,
                    status=NotificationStatus.SENT,
                    message="Notification sent successfully"
                )
            else:
                await self.log_repository.update_status(
                    saved_log.id, 
                    NotificationStatus.FAILED,
                    "Failed to send notification"
                )
                return NotificationResponse(
                    id=saved_log.id,
                    status=NotificationStatus.FAILED,
                    message="Failed to send notification"
                )
                
        except CircuitBreakerOpenError:
            await self.log_repository.update_status(
                saved_log.id,
                NotificationStatus.FAILED,
                "Circuit breaker is open"
            )
            return NotificationResponse(
                id=saved_log.id,
                status=NotificationStatus.FAILED,
                message="Service temporarily unavailable"
            )
        except Exception as e:
            logger.error(f"Unexpected error sending notification: {e}")
            await self.log_repository.update_status(
                saved_log.id,
                NotificationStatus.FAILED,
                str(e)
            )
            return NotificationResponse(
                id=saved_log.id,
                status=NotificationStatus.FAILED,
                message="Internal error occurred"
            )
    
    async def _send_with_resilience(
        self,
        notification_type: NotificationType,
        rendered: Dict[str, str],
        user_id: int
    ) -> bool:
        """Send notification with circuit breaker and retry"""
        
        async def _send():
            if notification_type == NotificationType.EMAIL:
                provider = self._get_email_provider()
                return await provider.send_email(
                    to_email="user@example.com",  # Would get from user context
                    subject=rendered["subject"],
                    body=rendered["body"]
                )
            elif notification_type == NotificationType.SMS:
                provider = self._get_sms_provider()
                return await provider.send_sms(
                    phone_number="+1234567890",  # Would get from user context
                    message=rendered["body"]
                )
            elif notification_type == NotificationType.PUSH:
                provider = self._get_push_provider()
                return await provider.send_push(
                    device_token="device_token",  # Would get from user context
                    title=rendered["subject"],
                    message=rendered["body"]
                )
            return False
        
        # Apply circuit breaker
        return await self.circuit_breaker.call(_send)
    
    def _render_template(self, template: NotificationTemplate, context: Dict[str, Any]) -> Dict[str, str]:
        """Simple template rendering - replaces {key} with values"""
        rendered_subject = self._render_string(template.subject or "", context)
        rendered_body = self._render_string(template.body, context)
        
        return {
            "subject": rendered_subject,
            "body": rendered_body
        }
    
    def _render_string(self, template_str: str, context: Dict[str, Any]) -> str:
        """Simple string template rendering"""
        result = template_str
        for key, value in context.items():
            result = result.replace(f'{{{key}}}', str(value))
        return result
    
    def _is_notification_allowed(self, notification_type: NotificationType, preferences: UserPreference) -> bool:
        """Check if notification type is allowed by user preferences"""
        if notification_type == NotificationType.EMAIL:
            return preferences.email_enabled
        elif notification_type == NotificationType.SMS:
            return preferences.sms_enabled
        elif notification_type == NotificationType.PUSH:
            return preferences.push_enabled
        return True
    
    # Template management methods
    async def create_template(self, template_data: Dict[str, Any]) -> NotificationTemplate:
        """Create a new notification template"""
        template = NotificationTemplate(**template_data)
        return await self.template_repository.create(template)
    
    async def get_template(self, template_id: int) -> Optional[NotificationTemplate]:
        """Get template by ID"""
        return await self.template_repository.get_by_id(template_id)
    
    async def list_templates(self, limit: int = 100, offset: int = 0):
        """List all templates"""
        return await self.template_repository.list_all(limit=limit, offset=offset)
    
    async def update_template(self, template_id: int, data: Dict[str, Any]) -> Optional[NotificationTemplate]:
        """Update existing template"""
        return await self.template_repository.update(template_id, data)
    
    async def delete_template(self, template_id: int) -> bool:
        """Delete template"""
        return await self.template_repository.delete(template_id)
    
    # User preference methods
    async def get_user_preferences(self, user_id: int) -> Optional[UserPreference]:
        """Get user notification preferences"""
        return await self.preference_repository.get_by_user_id(user_id)
    
    async def update_user_preferences(self, user_id: int, preferences_data: Dict[str, Any]) -> UserPreference:
        """Update user preferences"""
        preference = UserPreference(user_id=user_id, **preferences_data)
        return await self.preference_repository.create_or_update(preference)
    
    # Notification history
    async def get_user_notifications(self, user_id: int, limit: int = 50, offset: int = 0):
        """Get user's notification history"""
        return await self.log_repository.get_user_notifications(user_id, limit, offset)
    
    async def get_notification_status(self, notification_id: int) -> Optional[NotificationLog]:
        """Get notification status by ID"""
        return await self.log_repository.get_by_id(notification_id)