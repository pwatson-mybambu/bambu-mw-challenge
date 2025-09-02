"""
Domain and database models for the notification service.
Includes both Pydantic domain models and SQLAlchemy database models.
"""
from datetime import datetime, time
from enum import Enum
from typing import Optional, Dict, Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import String, Text, DateTime, Integer, Boolean, JSON, Time, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from database.connection import Base


class NotificationType(str, Enum):
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class NotificationStatus(str, Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"


class NotificationTemplate(BaseModel):
    """Domain model for notification templates"""
    id: Optional[int] = None
    name: str = Field(..., min_length=1, max_length=100)
    subject: Optional[str] = Field(None, max_length=255)
    body: str = Field(..., min_length=1)
    type: NotificationType
    variables: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class NotificationLog(BaseModel):
    """Domain model for notification logs"""
    id: Optional[int] = None
    user_id: int = Field(..., gt=0)
    template_id: Optional[int] = None
    type: NotificationType
    status: NotificationStatus = NotificationStatus.PENDING
    sent_at: Optional[datetime] = None
    error_message: Optional[str] = None
    data: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class UserPreference(BaseModel):
    """Domain model for user notification preferences"""
    id: Optional[int] = None
    user_id: int = Field(..., gt=0)
    email_enabled: bool = True
    sms_enabled: bool = True
    push_enabled: bool = True
    quiet_hours_start: Optional[time] = None
    quiet_hours_end: Optional[time] = None
    max_emails_per_day: int = Field(default=10, ge=1)
    max_sms_per_day: int = Field(default=5, ge=1)
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class NotificationRequest(BaseModel):
    """Request to send a notification"""
    user_id: int = Field(..., gt=0)
    template_name: str = Field(..., min_length=1)
    context: Dict[str, Any] = Field(default_factory=dict)
    priority: str = Field(default="normal")  # normal, high, urgent
    scheduled_at: Optional[datetime] = None


class NotificationResponse(BaseModel):
    """Response after notification processing"""
    id: int
    status: NotificationStatus
    message: str
    retry_count: int = 0


class UserContext(BaseModel):
    """User context passed from identity service via events"""
    user_id: int
    email: str
    phone_number: Optional[str] = None
    device_token: Optional[str] = None
    timezone: str = "UTC"
    is_active: bool = True


class NotificationEvent(BaseModel):
    """Event for notification processing"""
    event_id: UUID = Field(default_factory=uuid4)
    event_type: str
    aggregate_id: str
    user_id: int
    correlation_id: Optional[str] = None
    causation_id: Optional[str] = None
    payload: Dict[str, Any]
    data: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    version: int = 1


# SQLAlchemy Database Models

class NotificationTemplateModel(Base):
    """SQLAlchemy model for notification templates"""
    __tablename__ = "notification_templates"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    variables: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        server_default=func.now(), 
        onupdate=func.now()
    )
    
    def __repr__(self) -> str:
        return f"<NotificationTemplate(id={self.id}, name='{self.name}', type='{self.type}')>"


class NotificationLogModel(Base):
    """SQLAlchemy model for notification logs"""
    __tablename__ = "notification_logs"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    template_id: Mapped[int] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    data: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    
    # Add indexes for performance
    __table_args__ = (
        Index('ix_notification_logs_user_created', 'user_id', 'created_at'),
        Index('ix_notification_logs_status_type', 'status', 'type'),
        Index('ix_notification_logs_template', 'template_id'),
    )
    
    def __repr__(self) -> str:
        return f"<NotificationLog(id={self.id}, user_id={self.user_id}, status='{self.status}')>"


class UserPreferenceModel(Base):
    """SQLAlchemy model for user notification preferences"""
    __tablename__ = "user_preferences"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    push_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    quiet_hours_start: Mapped[datetime] = mapped_column(Time, nullable=True)
    quiet_hours_end: Mapped[datetime] = mapped_column(Time, nullable=True)
    max_emails_per_day: Mapped[int] = mapped_column(Integer, default=10)
    max_sms_per_day: Mapped[int] = mapped_column(Integer, default=5)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        server_default=func.now(), 
        onupdate=func.now()
    )
    
    def __repr__(self) -> str:
        return f"<UserPreference(id={self.id}, user_id={self.user_id})>"