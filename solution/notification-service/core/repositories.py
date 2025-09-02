"""
Database repositories for data access.
Simple concrete implementations for accessing notification data.
"""
from typing import List, Optional, Dict, Any

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import (
    NotificationTemplate,
    NotificationLog,
    UserPreference,
    NotificationType,
    NotificationStatus,
    NotificationTemplateModel,
    NotificationLogModel,
    UserPreferenceModel
)


class NotificationTemplateRepository:
    """Repository for notification templates"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def create(self, template: NotificationTemplate) -> NotificationTemplate:
        """Create a new template"""
        db_template = NotificationTemplateModel(
            name=template.name,
            subject=template.subject,
            body=template.body,
            type=template.type.value,
            variables=template.variables
        )
        
        self.session.add(db_template)
        await self.session.commit()
        await self.session.refresh(db_template)
        
        return self._to_domain_model(db_template)
    
    async def get_by_id(self, template_id: int) -> Optional[NotificationTemplate]:
        """Get template by ID"""
        stmt = select(NotificationTemplateModel).where(NotificationTemplateModel.id == template_id)
        result = await self.session.execute(stmt)
        db_template = result.scalar_one_or_none()
        
        return self._to_domain_model(db_template) if db_template else None
    
    async def get_by_name(self, name: str) -> Optional[NotificationTemplate]:
        """Get template by name"""
        stmt = select(NotificationTemplateModel).where(NotificationTemplateModel.name == name)
        result = await self.session.execute(stmt)
        db_template = result.scalar_one_or_none()
        
        return self._to_domain_model(db_template) if db_template else None
    
    async def list_all(self, limit: int = 100, offset: int = 0) -> List[NotificationTemplate]:
        """List all templates with pagination"""
        stmt = (
            select(NotificationTemplateModel)
            .order_by(NotificationTemplateModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        db_templates = result.scalars().all()
        
        return [self._to_domain_model(t) for t in db_templates]
    
    async def update(self, template_id: int, data: Dict[str, Any]) -> Optional[NotificationTemplate]:
        """Update template"""
        if 'type' in data and hasattr(data['type'], 'value'):
            data['type'] = data['type'].value
        
        stmt = (
            update(NotificationTemplateModel)
            .where(NotificationTemplateModel.id == template_id)
            .values(**data)
            .returning(NotificationTemplateModel)
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        
        db_template = result.scalar_one_or_none()
        return self._to_domain_model(db_template) if db_template else None
    
    async def delete(self, template_id: int) -> bool:
        """Delete template"""
        stmt = delete(NotificationTemplateModel).where(NotificationTemplateModel.id == template_id)
        result = await self.session.execute(stmt)
        await self.session.commit()
        
        return result.rowcount > 0
    
    def _to_domain_model(self, db_template: NotificationTemplateModel) -> NotificationTemplate:
        """Convert database model to domain model"""
        return NotificationTemplate(
            id=db_template.id,
            name=db_template.name,
            subject=db_template.subject,
            body=db_template.body,
            type=NotificationType(db_template.type),
            variables=db_template.variables,
            created_at=db_template.created_at,
            updated_at=db_template.updated_at
        )


class NotificationLogRepository:
    """Repository for notification logs"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def create(self, log: NotificationLog) -> NotificationLog:
        """Create a new notification log"""
        db_log = NotificationLogModel(
            user_id=log.user_id,
            template_id=log.template_id,
            type=log.type.value,
            status=log.status.value,
            sent_at=log.sent_at,
            error_message=log.error_message,
            data=log.data
        )
        
        self.session.add(db_log)
        await self.session.commit()
        await self.session.refresh(db_log)
        
        return self._to_domain_model(db_log)
    
    async def get_by_id(self, log_id: int) -> Optional[NotificationLog]:
        """Get notification log by ID"""
        stmt = select(NotificationLogModel).where(NotificationLogModel.id == log_id)
        result = await self.session.execute(stmt)
        db_log = result.scalar_one_or_none()
        
        return self._to_domain_model(db_log) if db_log else None
    
    async def get_user_notifications(
        self,
        user_id: int,
        limit: int = 50,
        offset: int = 0
    ) -> List[NotificationLog]:
        """Get user's notification history"""
        stmt = (
            select(NotificationLogModel)
            .where(NotificationLogModel.user_id == user_id)
            .order_by(NotificationLogModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        
        result = await self.session.execute(stmt)
        db_logs = result.scalars().all()
        
        return [self._to_domain_model(log) for log in db_logs]
    
    async def update_status(
        self,
        log_id: int,
        status: NotificationStatus,
        error_message: Optional[str] = None
    ) -> Optional[NotificationLog]:
        """Update notification status"""
        update_data = {"status": status.value}
        if error_message is not None:
            update_data["error_message"] = error_message
            
        stmt = (
            update(NotificationLogModel)
            .where(NotificationLogModel.id == log_id)
            .values(**update_data)
            .returning(NotificationLogModel)
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        
        db_log = result.scalar_one_or_none()
        return self._to_domain_model(db_log) if db_log else None
    
    def _to_domain_model(self, db_log: NotificationLogModel) -> NotificationLog:
        """Convert database model to domain model"""
        return NotificationLog(
            id=db_log.id,
            user_id=db_log.user_id,
            template_id=db_log.template_id,
            type=NotificationType(db_log.type),
            status=NotificationStatus(db_log.status),
            sent_at=db_log.sent_at,
            error_message=db_log.error_message,
            data=db_log.data,
            created_at=db_log.created_at
        )


class UserPreferenceRepository:
    """Repository for user preferences"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_by_user_id(self, user_id: int) -> Optional[UserPreference]:
        """Get user preferences by user ID"""
        stmt = select(UserPreferenceModel).where(UserPreferenceModel.user_id == user_id)
        result = await self.session.execute(stmt)
        db_preference = result.scalar_one_or_none()
        
        return self._to_domain_model(db_preference) if db_preference else None
    
    async def create_or_update(self, preference: UserPreference) -> UserPreference:
        """Create or update user preference"""
        existing = await self.get_by_user_id(preference.user_id)
        
        if existing:
            # Update existing
            stmt = (
                update(UserPreferenceModel)
                .where(UserPreferenceModel.user_id == preference.user_id)
                .values(
                    email_enabled=preference.email_enabled,
                    sms_enabled=preference.sms_enabled,
                    push_enabled=preference.push_enabled,
                    quiet_hours_start=preference.quiet_hours_start,
                    quiet_hours_end=preference.quiet_hours_end,
                    max_emails_per_day=preference.max_emails_per_day,
                    max_sms_per_day=preference.max_sms_per_day
                )
                .returning(UserPreferenceModel)
            )
            result = await self.session.execute(stmt)
            await self.session.commit()
            db_preference = result.scalar_one()
        else:
            # Create new
            db_preference = UserPreferenceModel(
                user_id=preference.user_id,
                email_enabled=preference.email_enabled,
                sms_enabled=preference.sms_enabled,
                push_enabled=preference.push_enabled,
                quiet_hours_start=preference.quiet_hours_start,
                quiet_hours_end=preference.quiet_hours_end,
                max_emails_per_day=preference.max_emails_per_day,
                max_sms_per_day=preference.max_sms_per_day
            )
            
            self.session.add(db_preference)
            await self.session.commit()
            await self.session.refresh(db_preference)
        
        return self._to_domain_model(db_preference)
    
    def _to_domain_model(self, db_preference: UserPreferenceModel) -> UserPreference:
        """Convert database model to domain model"""
        return UserPreference(
            id=db_preference.id,
            user_id=db_preference.user_id,
            email_enabled=db_preference.email_enabled,
            sms_enabled=db_preference.sms_enabled,
            push_enabled=db_preference.push_enabled,
            quiet_hours_start=db_preference.quiet_hours_start,
            quiet_hours_end=db_preference.quiet_hours_end,
            max_emails_per_day=db_preference.max_emails_per_day,
            max_sms_per_day=db_preference.max_sms_per_day,
            updated_at=db_preference.updated_at
        )