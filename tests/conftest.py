"""
Pytest fixtures for testing the notification service.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import AsyncGenerator
from uuid import uuid4

# Import path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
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


# ------------------------- Helpers -------------------------

def _is_integration(request: pytest.FixtureRequest) -> bool:
    return f"tests{os.sep}integration" in str(request.node.fspath)


class _AdaptiveProxy:
    """
    Adaptive proxy for async callsites:
    - If there's a running loop, return coroutine (caller will await).
    - If not, run to completion with a temporary event loop.
    """

    def __init__(self, factory):
        self._factory = factory

    def __getattr__(self, name):
        async def _call_async(*args, **kwargs):
            repo = self._factory()
            method = getattr(repo, name)
            return await method(*args, **kwargs)

        def _adaptive(*args, **kwargs):
            try:
                asyncio.get_running_loop()
                return _call_async(*args, **kwargs)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                try:
                    asyncio.set_event_loop(loop)
                    return loop.run_until_complete(_call_async(*args, **kwargs))
                finally:
                    try:
                        loop.close()
                    finally:
                        asyncio.set_event_loop(asyncio.new_event_loop())

        return _adaptive


# --------------------- SQLite (unit) -----------------------

@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    async_session = sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
        await session.rollback()


# ------------------- Repo fixtures ------------------------

@pytest_asyncio.fixture
async def notification_template_repo(request, db_session) -> NotificationTemplateRepository:
    if _is_integration(request):
        from infra.database.connection import async_session_factory

        def _factory():
            return NotificationTemplateRepository(async_session_factory())

        class _IntegrationRepo(_AdaptiveProxy):
            def __init__(self):
                super().__init__(lambda: NotificationTemplateRepository(asyncio.get_event_loop().run_until_complete(async_session_factory().__aenter__())))  # not used

            def __getattr__(self, name):
                async def _call_async(*args, **kwargs):
                    async with async_session_factory() as s:
                        repo = NotificationTemplateRepository(s)
                        method = getattr(repo, name)
                        result = await method(*args, **kwargs)
                        await s.commit()
                        return result

                def _adaptive(*args, **kwargs):
                    try:
                        asyncio.get_running_loop()
                        return _call_async(*args, **kwargs)
                    except RuntimeError:
                        loop = asyncio.new_event_loop()
                        try:
                            asyncio.set_event_loop(loop)
                            return loop.run_until_complete(_call_async(*args, **kwargs))
                        finally:
                            try:
                                loop.close()
                            finally:
                                asyncio.set_event_loop(asyncio.new_event_loop())

                return _adaptive

        return _IntegrationRepo()

    class SyncRepoProxy:
        def __init__(self, repo):
            self._repo = repo

        def __getattr__(self, name):
            attr = getattr(self._repo, name)
            if asyncio.iscoroutinefunction(attr):
                def adaptive(*args, **kwargs):
                    try:
                        asyncio.get_running_loop()
                        return attr(*args, **kwargs)
                    except RuntimeError:
                        loop = asyncio.new_event_loop()
                        try:
                            asyncio.set_event_loop(loop)
                            return loop.run_until_complete(attr(*args, **kwargs))
                        finally:
                            try:
                                loop.close()
                            finally:
                                asyncio.set_event_loop(asyncio.new_event_loop())
                return adaptive
            return attr

    return SyncRepoProxy(NotificationTemplateRepository(db_session))


@pytest_asyncio.fixture
async def user_preference_repo(request, db_session) -> UserPreferenceRepository:
    if _is_integration(request):
        from infra.database.connection import async_session_factory

        class _IntegrationRepo:
            def __getattr__(self, name):
                async def _call_async(*args, **kwargs):
                    async with async_session_factory() as s:
                        repo = UserPreferenceRepository(s)
                        method = getattr(repo, name)
                        result = await method(*args, **kwargs)
                        await s.commit()
                        return result

                def _adaptive(*args, **kwargs):
                    try:
                        asyncio.get_running_loop()
                        return _call_async(*args, **kwargs)
                    except RuntimeError:
                        loop = asyncio.new_event_loop()
                        try:
                            asyncio.set_event_loop(loop)
                            return loop.run_until_complete(_call_async(*args, **kwargs))
                        finally:
                            try:
                                loop.close()
                            finally:
                                asyncio.set_event_loop(asyncio.new_event_loop())
                return _adaptive

        return _IntegrationRepo()

    # unit
    class SyncRepoProxy:
        def __init__(self, repo):
            self._repo = repo

        def __getattr__(self, name):
            attr = getattr(self._repo, name)
            if asyncio.iscoroutinefunction(attr):
                def adaptive(*args, **kwargs):
                    try:
                        asyncio.get_running_loop()
                        return attr(*args, **kwargs)
                    except RuntimeError:
                        loop = asyncio.new_event_loop()
                        try:
                            asyncio.set_event_loop(loop)
                            return loop.run_until_complete(attr(*args, **kwargs))
                        finally:
                            try:
                                loop.close()
                            finally:
                                asyncio.set_event_loop(asyncio.new_event_loop())
                return adaptive
            return attr

    return SyncRepoProxy(UserPreferenceRepository(db_session))


@pytest_asyncio.fixture
async def notification_log_repo(request, db_session) -> NotificationLogRepository:
    if _is_integration(request):
        from infra.database.connection import async_session_factory

        class _IntegrationRepo:
            def __getattr__(self, name):
                async def _call_async(*args, **kwargs):
                    async with async_session_factory() as s:
                        repo = NotificationLogRepository(s)
                        method = getattr(repo, name)
                        result = await method(*args, **kwargs)
                        await s.commit()
                        return result

                def _adaptive(*args, **kwargs):
                    try:
                        asyncio.get_running_loop()
                        return _call_async(*args, **kwargs)
                    except RuntimeError:
                        loop = asyncio.new_event_loop()
                        try:
                            asyncio.set_event_loop(loop)
                            return loop.run_until_complete(_call_async(*args, **kwargs))
                        finally:
                            try:
                                loop.close()
                            finally:
                                asyncio.set_event_loop(asyncio.new_event_loop())
                return _adaptive

        return _IntegrationRepo()

    return NotificationLogRepository(db_session)


# ------------------- Publisher mock ----------------------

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

    publisher.publish = mock_publish
    publisher.published_events = published_events
    return publisher


# ------------------- Sample fixtures ---------------------

def _new_user_id() -> int:
    return int(uuid4().int % 900000) + 100000


@pytest_asyncio.fixture
async def sample_template(request, notification_template_repo, db_session) -> NotificationTemplate:
    if _is_integration(request):
        from infra.database.connection import async_session_factory
        async with async_session_factory() as s:
            repo = NotificationTemplateRepository(s)
            obj = NotificationTemplate(
                name=f"test_template_{uuid4().hex[:8]}",
                subject="Test Subject",
                body="Hello, {{name}}!",
                type=NotificationType.EMAIL,
                variables={"name": "string"},
            )
            await repo.create(obj)
            await s.commit()
            return obj

    obj = NotificationTemplate(
        name=f"test_template_{uuid4().hex[:8]}",
        subject="Test Subject",
        body="Hello, {{name}}!",
        type=NotificationType.EMAIL,
        variables={"name": "string"},
    )
    await notification_template_repo.create(obj)
    await db_session.commit()
    return obj


@pytest_asyncio.fixture
async def sample_user_preference(request, user_preference_repo, db_session) -> UserPreference:
    if _is_integration(request):
        from infra.database.connection import async_session_factory
        async with async_session_factory() as s:
            repo = UserPreferenceRepository(s)
            obj = UserPreference(
                user_id=_new_user_id(),
                email_enabled=True,
                sms_enabled=True,
                push_enabled=True,
            )
            await repo.create(obj)
            await s.commit()
            return obj

    obj = UserPreference(
        user_id=_new_user_id(),
        email_enabled=True,
        sms_enabled=True,
        push_enabled=True,
    )
    await user_preference_repo.create(obj)
    await db_session.commit()
    return obj


@pytest_asyncio.fixture
async def sample_notification(request, notification_log_repo, sample_template, db_session) -> NotificationLog:
    if _is_integration(request):
        from infra.database.connection import async_session_factory
        async with async_session_factory() as s:
            repo = NotificationLogRepository(s)
            obj = NotificationLog(
                user_id=_new_user_id(),
                template_id=sample_template.id,
                type=NotificationType.EMAIL,
                status=NotificationStatus.PENDING,
                content="Hello, Test User!",
            )
            await repo.create(obj)
            await s.commit()
            return obj

    obj = NotificationLog(
        user_id=_new_user_id(),
        template_id=sample_template.id,
        type=NotificationType.EMAIL,
        status=NotificationStatus.PENDING,
        content="Hello, Test User!",
    )
    await notification_log_repo.create(obj)
    await db_session.commit()
    return obj


# ------------- Reset de base por prueba (integration) ---

@pytest.fixture(autouse=True)
def _clean_pg_per_test(request):
    if _is_integration(request) and os.getenv("TEST_DATABASE_URL"):
        from infra.database.connection import async_session_factory

        async def _truncate():
            async with async_session_factory() as s:
                # TRUNCATE con CASCADE para respetar FKs
                try:
                    await s.execute(text("TRUNCATE TABLE notification_logs RESTART IDENTITY CASCADE"))
                except Exception:
                    pass
                try:
                    await s.execute(text("TRUNCATE TABLE notification_templates RESTART IDENTITY CASCADE"))
                except Exception:
                    pass
                try:
                    await s.execute(text("TRUNCATE TABLE user_preferences RESTART IDENTITY CASCADE"))
                except Exception:
                    pass
                await s.commit()

        asyncio.run(_truncate())


# ------------------ FastAPI app & client -----------------

@pytest.fixture
def app(mock_event_publisher):
    app = build_app()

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
