from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class NotificationType(str, Enum):
    """Available notification channels."""

    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class NotificationStatus(str, Enum):
    """Lifecycle states for a notification."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"


# -----------------------------
# Notification Schemas
# -----------------------------
class NotificationBase(BaseModel):
    """Common fields for notifications."""

    user_id: str
    template_id: str
    type: NotificationType
    content: Optional[str] = None


class NotificationCreate(NotificationBase):
    """Payload to create a notification."""
    pass


class NotificationUpdate(BaseModel):
    """Allowed fields to update in a notification."""

    status: NotificationStatus


class Notification(NotificationBase):
    """Notification read model (as returned by the API)."""

    id: str
    status: NotificationStatus
    created_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None

    class Config:
        orm_mode = True


class NotificationResponse(BaseModel):
    """Standard response when a notification is accepted/created."""

    message: str
    notification_id: str


# -----------------------------
# Template Schemas
# -----------------------------
class TemplateBase(BaseModel):
    """Common fields for templates across channels."""

    name: str
    subject: Optional[str] = None
    body: str
    type: NotificationType
    variables: Optional[Dict[str, Any]] = None


class TemplateCreate(TemplateBase):
    """Payload to create a template."""
    pass


class TemplateUpdate(BaseModel):
    """Partial update for templates."""

    name: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None
    type: Optional[NotificationType] = None
    variables: Optional[Dict[str, Any]] = None


class Template(TemplateBase):
    """Template read model."""

    id: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        orm_mode = True


class TemplateResponse(BaseModel):
    """Standard response when a template is created/updated."""

    message: str
    template_id: str


# -----------------------------
# User Preference Schemas
# -----------------------------
class UserPreferenceBase(BaseModel):
    """Common fields for user notification preferences."""

    email_enabled: bool = True
    sms_enabled: bool = True
    push_enabled: bool = True


class UserPreferenceUpdate(UserPreferenceBase):
    """Payload to update user preferences."""
    pass


class UserPreference(UserPreferenceBase):
    """User preference read model."""

    user_id: str

    class Config:
        orm_mode = True


class UserPreferenceResponse(BaseModel):
    """Response for preference updates."""

    message: str
    user_id: str


# -----------------------------
# Pagination Schemas
# -----------------------------
class PaginatedResponse(BaseModel):
    """Generic pagination wrapper.

    Attributes:
        total: Total number of items available.
        items: Current page items.
    """

    total: int
    items: List[Any]
