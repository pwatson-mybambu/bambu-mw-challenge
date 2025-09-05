"""Test fixtures for the notification service.

This module provides fixtures for testing the notification service.
"""

import asyncio
import os
from typing import AsyncGenerator, List

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from core.models import Base, NotificationLog, NotificationTemplate, UserPreference
from core.repositories import (
    NotificationLogRepository,
    NotificationTemplateRepository,
    UserPreferenceRepository,
)

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/notification_service_test",
)


# --- Event loop for pytest-asyncio ---
@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


# --- Engine lifecycle (create/drop schema once per session) ---
@pytest.fixture(scope="session")
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Create a database engine and schema for the whole test session."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


# --- Hard reset tables before every test to avoid unique violations ---
@pytest.fixture(autouse=True)
async def _truncate_tables(db_engine: AsyncEngine):
    """Truncate all app tables before each test (function scope)."""
    async with AsyncSession(db_engine, expire_on_commit=False) as s:
        # Order doesn't matter with TRUNCATE ... CASCADE
        await s.execute(
            text(
                """
                TRUNCATE TABLE
                  notification_logs,
                  notification_templates,
                  user_preferences
                RESTART IDENTITY CASCADE;
                """
            )
        )
        await s.commit()
    # proceed with the test
    yield


# --- Function-scoped SQLAlchemy session (mostly for unit tests / seeders) ---
@pytest.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create a function-scoped async session."""
    async_session = sessionmaker(
        db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with async_session() as session:
        yield session
        # best-effort rollback of anything left uncommitted in unit tests
        try:
            await session.rollback()
        except Exception:
            pass


# --- Repositories for unit tests ---
@pytest.fixture
async def template_repository(db_session) -> NotificationTemplateRepository:
    return NotificationTemplateRepository(db_session)


@pytest.fixture
async def notification_repository(db_session) -> NotificationLogRepository:
    return NotificationLogRepository(db_session)


@pytest.fixture
async def preference_repository(db_session) -> UserPreferenceRepository:
    return UserPreferenceRepository(db_session)


# --- Sample seed data (committed so they're visible to other sessions) ---
@pytest.fixture
async def sample_templates(
    template_repository, db_session
) -> List[NotificationTemplate]:
    templates = [
        NotificationTemplate(
            name="Welcome Email",
            subject="Welcome to our service",
            body="Hello, {{name}}! Welcome to our service.",
            type="email",
            variables={"name": "string"},
        ),
        NotificationTemplate(
            name="Order Confirmation",
            subject="Order Confirmed",
            body="Your order #{{order_id}} has been confirmed.",
            type="email",
            variables={"order_id": "string"},
        ),
        NotificationTemplate(
            name="Password Reset",
            subject="Reset Your Password",
            body="Click here to reset your password: {{reset_link}}",
            type="email",
            variables={"reset_link": "string"},
        ),
    ]
    created: List[NotificationTemplate] = []
    for t in templates:
        created.append(await template_repository.create(t))
    await db_session.commit()  # make visible to request-scoped sessions
    return created


@pytest.fixture
async def sample_notifications(
    notification_repository, sample_templates, db_session
) -> List[NotificationLog]:
    logs = [
        NotificationLog(
            user_id=101,
            template_id=sample_templates[0].id,
            type="email",
            status="sent",
            content="Hello, John! Welcome to our service.",
        ),
        NotificationLog(
            user_id=101,
            template_id=sample_templates[1].id,
            type="email",
            status="pending",
            content="Your order #12345 has been confirmed.",
        ),
        NotificationLog(
            user_id=102,
            template_id=sample_templates[0].id,
            type="email",
            status="failed",
            content="Hello, Jane! Welcome to our service.",
            error_message="Failed to send email",
        ),
    ]
    for n in logs:
        await notification_repository.create(n)
    await db_session.commit()
    return logs


@pytest.fixture
async def sample_preferences(
    preference_repository, db_session
) -> List[UserPreference]:
    prefs = [
        UserPreference(user_id=101, email_enabled=True, sms_enabled=True, push_enabled=False),
        UserPreference(user_id=102, email_enabled=True, sms_enabled=False, push_enabled=True),
    ]
    for p in prefs:
        await preference_repository.create(p)
    await db_session.commit()
    return prefs


# --- Dependency override for FastAPI routes (new session per request) ---
@pytest.fixture
def override_get_db(db_engine):
    """Yield a fresh session per request and COMMIT on success.

    This ensures data created in one API request is visible to the next request.
    """
    async_session_factory = sessionmaker(
        db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async def _override_get_db():
        async with async_session_factory() as session:
            try:
                yield session
                # commit only if request handler didn't raise
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    return _override_get_db
