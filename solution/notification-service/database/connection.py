"""
Database connection and session management using SQLAlchemy async.
"""
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from utils.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models"""
    pass


# Global variables for lazy initialization
_engine = None
_async_session_maker = None


def get_engine():
    """Get database engine (lazy initialization)"""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            poolclass=NullPool if settings.testing else None,
            echo=settings.debug,
            future=True
        )
    return _engine


def get_session_maker():
    """Get session maker (lazy initialization)"""
    global _async_session_maker
    if _async_session_maker is None:
        _async_session_maker = async_sessionmaker(
            get_engine(),
            class_=AsyncSession,
            expire_on_commit=False
        )
    return _async_session_maker


async def init_db():
    """Initialize database - create tables"""
    engine = get_engine()
    async with engine.begin() as conn:
        # Import all models to ensure they're registered
        
        # Create all tables
        await conn.run_sync(Base.metadata.create_all)


async def close_db():
    """Close database connections"""
    engine = get_engine()
    await engine.dispose()


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency to get database session"""
    session_maker = get_session_maker()
    async with session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_transaction():
    """Context manager for database transactions"""
    session_maker = get_session_maker()
    async with session_maker() as session:
        async with session.begin():
            try:
                yield session
            except Exception:
                await session.rollback()
                raise