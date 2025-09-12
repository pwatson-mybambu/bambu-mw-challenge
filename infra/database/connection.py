"""Database connection configuration."""

from __future__ import annotations

import os
from typing import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

load_dotenv()

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "notification_service")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")

DEFAULT_DATABASE_URL = (
    f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

DATABASE_URL = TEST_DATABASE_URL or DEFAULT_DATABASE_URL

# Use NullPool when running tests against Postgres to avoid connection reuse issues
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    poolclass=NullPool if TEST_DATABASE_URL else None,
)

async_session_factory = async_sessionmaker(
    engine,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a new session with commit/rollback semantics."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create a clean schema in the target database."""
    from core.models import Base

    async with engine.begin() as conn:
        # Drop tables first
        await conn.run_sync(Base.metadata.drop_all)

        # If running on Postgres, drop enum types to prevent duplicate-type errors
        if DATABASE_URL.startswith("postgresql+asyncpg://"):
            try:
                await conn.execute(text('DROP TYPE IF EXISTS "notification_type" CASCADE'))
                await conn.execute(text('DROP TYPE IF EXISTS "notification_status" CASCADE'))
            except Exception:
                pass

        # Recreate tables
        await conn.run_sync(Base.metadata.create_all)


async def close_db_connection() -> None:
    """Dispose the engine."""
    await engine.dispose()
