# core/models.py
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
from sqlalchemy.orm import DeclarativeBase, relationship


# -------------------------
# Declarative Base (2.0 API)
# -------------------------
class Base(DeclarativeBase):
    """Single metadata registry for all models."""
    pass


# -------------------------
# Enums
# -------------------------
class NotificationType(str, enum.Enum):
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"


class NotificationStatus(str, enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"


# Reuse the same SQLAlchemy Enum objects across columns (prevents duplicate type DDL on PG)
NotificationTypeEnum = Enum(
    NotificationType,
    name="notification_type",
    values_callable=lambda e: [m.value for m in e],
)
NotificationStatusEnum = Enum(
    NotificationStatus,
    name="notification_status",
    values_callable=lambda e: [m.value for m in e],
)


# -------------------------
# Models
# -------------------------
class NotificationTemplate(Base):
    """Reusable template for notifications."""
    __tablename__ = "notification_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False)
    subject = Column(String(255))
    body = Column(Text, nullable=False)
    type = Column(NotificationTypeEnum, nullable=False)
    variables = Column(JSON)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    notifications = relationship(
        "NotificationLog",
        back_populates="template",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<NotificationTemplate id={self.id} name={self.name!r} type={getattr(self.type, 'value', self.type)}>"


class NotificationLog(Base):
    """Each send/attempt record."""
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
    type = Column(NotificationTypeEnum, nullable=False)
    status = Column(NotificationStatusEnum, nullable=False, default=NotificationStatus.PENDING)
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
        return f"<NotificationLog id={self.id} user_id={self.user_id} status={getattr(self.status, 'value', self.status)}>"


class UserPreference(Base):
    """Channel toggles and optional quiet hours per user."""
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
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<UserPreference id={self.id} user_id={self.user_id}>"
