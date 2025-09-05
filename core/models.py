from __future__ import annotations

import enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Time,
    func,
)
from sqlalchemy.orm import relationship

from database.connection import Base


class NotificationType(str, enum.Enum):
    """Enumeration of notification types."""

    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class NotificationStatus(str, enum.Enum):
    """Enumeration of notification statuses."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"


class NotificationTemplate(Base):
    """Notification template model.

    Represents a reusable template for notifications.
    """

    __tablename__ = "notification_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False)
    subject = Column(String(255))
    body = Column(Text, nullable=False)
    type = Column(
        Enum(
            NotificationType,
            name="notification_type",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    variables = Column(JSON)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    notifications = relationship(
        "NotificationLog",
        back_populates="template",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        """Return string representation of the model."""

        return f"<NotificationTemplate(id={self.id}, name='{self.name}', type='{self.type}')>"


class NotificationLog(Base):
    """Notification log model.

    Stores each attempt or send record for a notification.
    """

    __tablename__ = "notification_logs"
    __table_args__ = (
        Index("ix_notification_logs_user_created_at", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False)
    template_id = Column(
        Integer,
        ForeignKey("notification_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    type = Column(
        Enum(
            NotificationType,
            name="notification_type",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    status = Column(
        Enum(
            NotificationStatus,
            name="notification_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=NotificationStatus.PENDING,
    )
    content = Column(Text)
    sent_at = Column(DateTime)
    error_message = Column(Text)
    meta_data = Column(JSON)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    # Relationships
    template = relationship(
        "NotificationTemplate",
        back_populates="notifications",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        """Return string representation of the model."""

        return f"<NotificationLog(id={self.id}, user_id={self.user_id}, status='{self.status}')>"


class UserPreference(Base):
    """User preference model.

    Stores channel toggles and optional quiet hours per user.
    """

    __tablename__ = "user_preferences"
    __table_args__ = (
        # Enforce that quiet hours are either both NULL or both set
        CheckConstraint(
            "(quiet_hours_start IS NULL) = (quiet_hours_end IS NULL)",
            name="chk_quiet_hours_pair",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, unique=True, nullable=False)
    email_enabled = Column(Boolean, nullable=False, default=True)
    sms_enabled = Column(Boolean, nullable=False, default=True)
    push_enabled = Column(Boolean, nullable=False, default=True)
    quiet_hours_start = Column(Time)
    quiet_hours_end = Column(Time)
    updated_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        """Return string representation of the model."""

        return f"<UserPreference(id={self.id}, user_id={self.user_id})>"
