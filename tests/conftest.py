"""
Pytest fixtures for the notification service.

Design:
- Unit tests: run on in-memory SQLite with a single event loop (pytest-asyncio).
- Integration tests: run on Postgres without crossing event loops with FastAPI/TestClient.
  Repositories get an isolated engine/session per call to avoid cross-loop futures.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import AsyncGenerator, Callable, Type, Any
from uuid import uuid4

# Make the project importable from tests/
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from core.models import (
    Base,
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
    NotificationType,
    UserPreference,
)
from core.repositories import (
    NotificationLogRepository,
    NotificationTemplateRepository,
    UserPreferenceRepository,
)
from events.publisher import EventPublisher
from main import build_app


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/notification_service_test",
)

def _is_integration(request: pytest.FixtureRequest) -> bool:
    """Returns True if the test resides under tests/integration."""
    return f"tests{os.sep}integration" in str(request.node.fspath)


@pytest.fixture(scope="session", autouse=True)
def _install_lazy_event_loop_policy():
    """
    Replace the default event loop policy with a lazy one that creates and
    installs a loop whenever asyncio.get_event_loop() is called without one.
    This fixes sync tests that call run_until_complete(...) in Python 3.11.
    """
    # Keep a reference to the original policy so we can restore on teardown if needed
    original_policy = asyncio.get_event_loop_policy()

    class _LazyPolicy(asyncio.DefaultEventLoopPolicy):
        def get_event_loop(self):
            try:
                return super().get_event_loop()
            except RuntimeError:
                loop = self.new_event_loop()
                self.set_event_loop(loop)
                return loop

    asyncio.set_event_loop_policy(_LazyPolicy())
    try:
        yield
    finally:
        # Optional: restore original policy after the whole test session
        asyncio.set_event_loop_policy(original_policy)

@pytest.fixture(autouse=True, scope="function")
def _ensure_loop_for_sync_tests(request):
    """
    For integration tests (sync tests calling asyncio.get_event_loop().run_until_complete):
    always create and install a fresh event loop for the test, then close it.
    """
    if f"tests{os.sep}integration" not in str(request.node.fspath):
        # Do nothing for non-integration tests (unit tests use pytest-asyncio's loop)
        yield
        return

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        yield
    finally:
        try:
            asyncio.set_event_loop(None)
        finally:
            loop.close()

# --------------------------------------------------------------------------------------
# Ensure Postgres schema exists once per test session (no pytest event_loop usage)
# --------------------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def _ensure_pg_schema():
    """
    If TEST_DATABASE_URL is set, create all tables once at session start.
    We use asyncio.run(...) here so we don't depend on pytest's event_loop fixture
    and avoid ScopeMismatch errors.
    """
    if not os.getenv("TEST_DATABASE_URL"):
        return

    async def _create():
        engine = create_async_engine(TEST_DB_URL, echo=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()

    asyncio.run(_create())


# --------------------------------------------------------------------------------------
# Unit test setup (SQLite, single event loop managed by pytest-asyncio)
# --------------------------------------------------------------------------------------

@pytest_asyncio.fixture
async def db_engine() -> AsyncGenerator[AsyncEngine, None]:
    """In-memory SQLite engine for unit tests."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """AsyncSession bound to the unit SQLite engine."""
    async_session = sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
        await session.rollback()


# --------------------------------------------------------------------------------------
# Integration repo proxy (no creating/running loops inside a running loop)
# --------------------------------------------------------------------------------------

def _make_integration_repo_proxy(repo_cls: Type[Any]) -> Any:
    """
    For integration tests:
      - If an event loop is already running: return a coroutine the caller/testing
        context can await (TestClient path).
      - If no loop is running: run the coroutine with asyncio.run(...).
      - Each call creates its own AsyncEngine/Session, commits, and disposes the engine.
        This avoids cross-loop futures and engine reuse problems.
    """
    class _Proxy:
        def __getattr__(self, name: str) -> Callable[..., Any]:
            async def _call_async(*args, **kwargs):
                engine = create_async_engine(TEST_DB_URL, echo=False)
                try:
                    async_session = sessionmaker(
                        engine, class_=AsyncSession, expire_on_commit=False
                    )
                    async with async_session() as session:
                        repo = repo_cls(session)
                        method = getattr(repo, name)
                        result = await method(*args, **kwargs)
                        try:
                            await session.commit()
                        except Exception:
                            await session.rollback()
                            raise
                        return result
                finally:
                    await engine.dispose()

            def _call(*args, **kwargs):
                try:
                    asyncio.get_running_loop()
                    # A loop is running: return coroutine to be awaited by the caller.
                    return _call_async(*args, **kwargs)
                except RuntimeError:
                    # No loop: run to completion here.
                    return asyncio.run(_call_async(*args, **kwargs))

            return _call

    return _Proxy()


# --------------------------------------------------------------------------------------
# Repo fixtures (unit uses SQLite repos; integration uses proxies)
# --------------------------------------------------------------------------------------

@pytest_asyncio.fixture
async def notification_template_repo(request, db_session) -> NotificationTemplateRepository:
    if _is_integration(request):
        return _make_integration_repo_proxy(NotificationTemplateRepository)
    return NotificationTemplateRepository(db_session)

@pytest_asyncio.fixture
async def user_preference_repo(request, db_session) -> UserPreferenceRepository:
    if _is_integration(request):
        return _make_integration_repo_proxy(UserPreferenceRepository)
    return UserPreferenceRepository(db_session)

@pytest_asyncio.fixture
async def notification_log_repo(request, db_session) -> NotificationLogRepository:
    if _is_integration(request):
        return _make_integration_repo_proxy(NotificationLogRepository)
    return NotificationLogRepository(db_session)


# --------------------------------------------------------------------------------------
# Event publisher mock
# --------------------------------------------------------------------------------------

@pytest.fixture
def mock_event_publisher() -> EventPublisher:
    publisher = EventPublisher(broker_url="memory://")
    published_events = []

    def mock_publish(routing_key, payload, **kwargs):
        published_events.append(
            {"routing_key": routing_key, "payload": payload, "kwargs": kwargs}
        )
        return {
            "ok": True,
            "message_id": "test-id",
            "exchange": "test",
            "routing_key": routing_key,
        }

    publisher.publish = mock_publish  # type: ignore[attr-defined]
    publisher.published_events = published_events  # type: ignore[attr-defined]
    return publisher


# --------------------------------------------------------------------------------------
# Sample data fixtures — async and always return ORM objects (unit & integration)
# --------------------------------------------------------------------------------------

def _new_user_id() -> int:
    return int(uuid4().int % 900000) + 100000


@pytest_asyncio.fixture
async def sample_template(request, notification_template_repo, db_session) -> NotificationTemplate:
    """
    Create a NotificationTemplate via repo/proxy and return the ORM object.
    Unit path: ensure id is visible by flush/refresh/commit on the shared session.
    """
    obj = NotificationTemplate(
        name=f"test_template_{uuid4().hex[:8]}",
        subject="Test Subject",
        body="Hello, {{name}}!",
        type=NotificationType.EMAIL,
        variables={"name": "string"},
    )

    created = notification_template_repo.create(obj)
    if asyncio.iscoroutine(created):
        await created

    if not _is_integration(request):
        await db_session.flush()
        await db_session.refresh(obj)
        await db_session.commit()

    return obj


@pytest_asyncio.fixture
async def sample_user_preference(request, user_preference_repo, db_session) -> UserPreference:
    """
    Create a UserPreference via repo/proxy and return the ORM object.
    """
    obj = UserPreference(
        user_id=_new_user_id(),
        email_enabled=True,
        sms_enabled=True,
        push_enabled=True,
    )

    created = user_preference_repo.create(obj)
    if asyncio.iscoroutine(created):
        await created

    if not _is_integration(request):
        await db_session.flush()
        await db_session.refresh(obj)
        await db_session.commit()

    return obj


@pytest_asyncio.fixture
async def sample_notification(
    request,
    notification_log_repo,
    sample_template: NotificationTemplate,
    sample_user_preference: UserPreference,
    db_session,
) -> NotificationLog:
    """
    Create a NotificationLog via repo/proxy and return the ORM object.
    """
    obj = NotificationLog(
        user_id=int(sample_user_preference.user_id),
        template_id=int(sample_template.id),
        type=NotificationType.EMAIL,
        status=NotificationStatus.PENDING,
        content="Hello, Test User!",
    )

    created = notification_log_repo.create(obj)
    if asyncio.iscoroutine(created):
        await created

    if not _is_integration(request):
        await db_session.flush()
        await db_session.refresh(obj)
        await db_session.commit()

    return obj


# --------------------------------------------------------------------------------------
# Integration DB cleanup per test — uses a temp engine in THIS fixture's loop
# --------------------------------------------------------------------------------------

@pytest_asyncio.fixture(autouse=True)
async def _clean_pg_per_test(request):
    """
    For integration tests: TRUNCATE all tables before each test using a temporary engine
    created in this fixture's loop (does not touch the app engine/loop).
    """
    if not _is_integration(request):
        return

    engine = create_async_engine(TEST_DB_URL, echo=False)
    try:
        async with engine.begin() as conn:
            for tbl in ("notification_logs", "notification_templates", "user_preferences"):
                try:
                    await conn.execute(text(f'TRUNCATE TABLE "{tbl}" RESTART IDENTITY CASCADE'))
                except Exception:
                    # Ignore if table doesn't exist (fresh DB)
                    pass
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------------------
# FastAPI app & TestClient
# --------------------------------------------------------------------------------------

@pytest.fixture
def app(mock_event_publisher):
    app = build_app()

    # Fresh DB session per request
    from infra.database.connection import get_db_session as real_get_db_session
    from infra.database.connection import async_session_factory

    async def _fresh_session_dep():
        async with async_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    app.dependency_overrides[real_get_db_session] = _fresh_session_dep

    from unittest.mock import patch
    with patch("events.publisher.get_publisher_from_env") as mock_get_publisher:
        mock_get_publisher.return_value = mock_event_publisher
        yield app


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c
