"""
Pydantic schemas for API request/response validation.
Provides clear contracts for the REST API.
"""
from datetime import datetime, time
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


# Health check schemas
class HealthResponse(BaseModel):
    status: str
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# Notification schemas
class SendNotificationRequest(BaseModel):
    user_id: int = Field(..., gt=0, description="ID of the user to send notification to")
    template_name: str = Field(..., min_length=1, description="Name of the notification template")
    context: Dict[str, Any] = Field(default_factory=dict, description="Template variables")
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    scheduled_at: Optional[datetime] = Field(None, description="When to send the notification")

    class Config:
        schema_extra = {
            "example": {
                "user_id": 123,
                "template_name": "welcome_email",
                "context": {
                    "user_name": "John Doe",
                    "activation_link": "https://example.com/activate/abc123"
                },
                "priority": "normal"
            }
        }


class SendNotificationResponse(BaseModel):
    id: int = Field(..., description="Notification ID for tracking")
    status: str = Field(..., description="Current notification status")
    message: str = Field(..., description="Human-readable status message")


class NotificationStatusResponse(BaseModel):
    id: int
    user_id: int
    template_id: Optional[int]
    type: str
    status: str
    sent_at: Optional[datetime]
    error_message: Optional[str]
    data: Dict[str, Any]
    created_at: Optional[datetime]


class UserNotificationsResponse(BaseModel):
    notifications: List[NotificationStatusResponse]
    total: int
    limit: int
    offset: int


# Template schemas
class CreateTemplateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Unique template name")
    subject: Optional[str] = Field(None, max_length=255, description="Email subject template")
    body: str = Field(..., min_length=1, description="Message body template")
    type: str = Field(..., pattern="^(email|sms|push)$", description="Notification type")
    variables: Dict[str, Any] = Field(default_factory=dict, description="Expected template variables")

    class Config:
        schema_extra = {
            "example": {
                "name": "welcome_email",
                "subject": "Welcome to {app_name}, {user_name}!",
                "body": "Hi {user_name},\n\nWelcome to {app_name}! Please click {activation_link} to activate your account.",
                "type": "email",
                "variables": {
                    "user_name": "string",
                    "app_name": "string", 
                    "activation_link": "string"
                }
            }
        }


class UpdateTemplateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, min_length=1)
    type: Optional[str] = Field(None, pattern="^(email|sms|push)$")
    variables: Optional[Dict[str, Any]] = None


class TemplateResponse(BaseModel):
    id: Optional[int]
    name: str
    subject: Optional[str]
    body: str
    type: str
    variables: Dict[str, Any]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


# User preferences schemas
class UpdateUserPreferencesRequest(BaseModel):
    email_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    quiet_hours_start: Optional[time] = None
    quiet_hours_end: Optional[time] = None
    max_emails_per_day: Optional[int] = Field(None, ge=1, le=100)
    max_sms_per_day: Optional[int] = Field(None, ge=1, le=50)

    class Config:
        schema_extra = {
            "example": {
                "email_enabled": True,
                "sms_enabled": False,
                "push_enabled": True,
                "quiet_hours_start": "22:00",
                "quiet_hours_end": "08:00",
                "max_emails_per_day": 5,
                "max_sms_per_day": 2
            }
        }


class UserPreferencesResponse(BaseModel):
    id: Optional[int]
    user_id: int
    email_enabled: bool
    sms_enabled: bool
    push_enabled: bool
    quiet_hours_start: Optional[time]
    quiet_hours_end: Optional[time]
    max_emails_per_day: int
    max_sms_per_day: int
    updated_at: Optional[datetime]


# Error schemas
class ErrorResponse(BaseModel):
    detail: str
    error_code: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ValidationErrorResponse(BaseModel):
    detail: List[Dict[str, Any]]
    timestamp: datetime = Field(default_factory=datetime.utcnow)