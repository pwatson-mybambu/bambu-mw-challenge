from __future__ import annotations

from typing import Any, Dict, Generic, List, Optional, Type, TypeVar

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import NotificationLog, NotificationTemplate, UserPreference


T = TypeVar("T")


class BaseRepository(Generic[T]):
    """Base repository for common database operations.

    Provides generic CRUD operations for SQLAlchemy ORM models.
    """

    def __init__(self, session: AsyncSession, model_class: Type[T]) -> None:
        """Initialize the repository.

        Args:
            session: The async SQLAlchemy session to use.
            model_class: The SQLAlchemy ORM model class.
        """
        self.session = session
        self.model_class = model_class

    async def get_by_id(self, id: int) -> Optional[T]:
        """Get an entity by its ID.

        Args:
            id: The ID of the entity to retrieve.

        Returns:
            The entity if found, otherwise None.
        """
        entity = await self.session.get(self.model_class, id)

        return entity

    async def get_all(self, skip: int = 0, limit: int = 100) -> List[T]:
        """Get all entities with pagination.

        Args:
            skip: Number of entities to skip.
            limit: Maximum number of entities to return.

        Returns:
            A list of entities.
        """
        query = select(self.model_class).offset(skip).limit(limit)
        result = await self.session.execute(query)

        return list(result.scalars().all())

    async def create(self, entity: T) -> T:
        """Create a new entity.

        Args:
            entity: The entity to persist.

        Returns:
            The persisted entity (with PK populated after flush).
        """
        self.session.add(entity)
        await self.session.flush()

        return entity

    async def update(self, id: int, data: Dict[str, Any]) -> Optional[T]:
        """Update an entity by its ID.

        Args:
            id: The entity ID to update.
            data: A mapping of fields to new values.

        Returns:
            The updated entity if it exists, otherwise None.
        """
        query = (
            update(self.model_class)
            .where(self.model_class.id == id)
            .values(**data)
            .returning(self.model_class)
        )
        result = await self.session.execute(query)

        return result.scalars().first()

    async def delete(self, id: int) -> bool:
        """Delete an entity by its ID.

        Args:
            id: The entity ID to delete.

        Returns:
            True if a row was deleted, otherwise False.
        """
        query = delete(self.model_class).where(self.model_class.id == id)
        result = await self.session.execute(query)

        return (result.rowcount or 0) > 0


class NotificationTemplateRepository(BaseRepository[NotificationTemplate]):
    """Repository for notification templates."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize the repository.

        Args:
            session: The async SQLAlchemy session.
        """
        super().__init__(session, NotificationTemplate)

    async def get_by_name(self, name: str) -> Optional[NotificationTemplate]:
        """Get a template by its unique name.

        Args:
            name: Template name.

        Returns:
            The template if found, otherwise None.
        """
        query = select(NotificationTemplate).where(NotificationTemplate.name == name)
        result = await self.session.execute(query)

        return result.scalars().first()


class NotificationLogRepository(BaseRepository[NotificationLog]):
    """Repository for notification logs."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize the repository.

        Args:
            session: The async SQLAlchemy session.
        """
        super().__init__(session, NotificationLog)

    async def get_by_user_id(
        self, user_id: int, skip: int = 0, limit: int = 100
    ) -> List[NotificationLog]:
        """Get a user's notifications ordered by most recent.

        Args:
            user_id: The user ID.
            skip: Number of items to skip.
            limit: Max items to return.

        Returns:
            A list of NotificationLog rows for the user.
        """
        query = (
            select(NotificationLog)
            .where(NotificationLog.user_id == user_id)
            .order_by(NotificationLog.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(query)

        return list(result.scalars().all())


class UserPreferenceRepository(BaseRepository[UserPreference]):
    """Repository for user preferences."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize the repository.

        Args:
            session: The async SQLAlchemy session.
        """
        super().__init__(session, UserPreference)

    async def get_by_user_id(self, user_id: int) -> Optional[UserPreference]:
        """Get preferences for a specific user.

        Args:
            user_id: The user ID.

        Returns:
            The UserPreference if found, otherwise None.
        """
        query = select(UserPreference).where(UserPreference.user_id == user_id)
        result = await self.session.execute(query)

        return result.scalars().first()

    async def create_or_update(self, user_id: int, data: Dict[str, Any]) -> UserPreference:
        """Create or update preferences for a specific user.

        Args:
            user_id: The user ID.
            data: Partial preference fields to set.

        Returns:
            The created or updated UserPreference.
        """
        preference = await self.get_by_user_id(user_id)

        if preference:
            for key, value in data.items():
                setattr(preference, key, value)
        else:
            preference = UserPreference(user_id=user_id, **data)
            self.session.add(preference)

        await self.session.flush()

        return preference
