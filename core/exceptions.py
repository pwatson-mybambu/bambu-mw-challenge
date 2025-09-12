from __future__ import annotations

from typing import Optional


class NotificationError(Exception):
    """Base exception for notification-related errors."""
    def __init__(self, message: str, user_id: Optional[int] = None, template_id: Optional[int] = None):
        self.message = message
        self.user_id = user_id
        self.template_id = template_id
        super().__init__(message)


class ProviderTimeoutError(NotificationError):
    """Exception raised when a notification provider times out."""
    pass


class InvalidTemplateError(NotificationError):
    """Exception raised when a template is invalid or not found."""
    pass


class UserPreferenceError(NotificationError):
    """Exception raised when there's an issue with user preferences."""
    pass


class AdapterError(NotificationError):
    """Base exception for adapter-related errors."""
    pass


class EmailAdapterError(AdapterError):
    """Exception raised when there's an issue with the email adapter."""
    pass


class SMSAdapterError(AdapterError):
    """Exception raised when there's an issue with the SMS adapter."""
    pass


class PushAdapterError(AdapterError):
    """Exception raised when there's an issue with the push adapter."""
    pass