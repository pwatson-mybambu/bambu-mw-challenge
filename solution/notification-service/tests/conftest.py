"""
Pytest configuration and shared fixtures.
"""
import pytest
import asyncio
from unittest.mock import Mock, AsyncMock

from core.models import (
    NotificationTemplate,
    NotificationLog, 
    UserPreference,
    UserContext,
    NotificationType,
    NotificationStatus
)
from utils.config import Settings


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def test_settings():
    """Test configuration settings"""
    return Settings(
        database_url="sqlite+aiosqlite:///test.db",
        redis_url="redis://localhost:6379/1",
        testing=True,
        debug=True,
        log_level="DEBUG"
    )


@pytest.fixture
def sample_user_context():
    """Sample user context for testing"""
    return UserContext(
        user_id=123,
        email="test@example.com",
        phone_number="+1234567890",
        device_token="test_device_token",
        timezone="UTC",
        is_active=True
    )


@pytest.fixture
def sample_notification_template():
    """Sample notification template"""
    return NotificationTemplate(
        id=1,
        name="test_welcome",
        subject="Welcome {user_name}!",
        body="Hello {user_name}, welcome to our service!",
        type=NotificationType.EMAIL,
        variables={"user_name": "string"}
    )


@pytest.fixture
def sample_user_preferences():
    """Sample user preferences"""
    return UserPreference(
        id=1,
        user_id=123,
        email_enabled=True,
        sms_enabled=True,
        push_enabled=True,
        max_emails_per_day=10,
        max_sms_per_day=5
    )


@pytest.fixture
def sample_notification_log():
    """Sample notification log"""
    return NotificationLog(
        id=1,
        user_id=123,
        template_id=1,
        type=NotificationType.EMAIL,
        status=NotificationStatus.SENT,
        data={"test": True}
    )


@pytest.fixture
def mock_template_repository():
    """Mock template repository"""
    repo = Mock()
    repo.create = AsyncMock()
    repo.get_by_id = AsyncMock()
    repo.get_by_name = AsyncMock()
    repo.list_all = AsyncMock()
    repo.update = AsyncMock()
    repo.delete = AsyncMock()
    return repo


@pytest.fixture
def mock_log_repository():
    """Mock notification log repository"""
    repo = Mock()
    repo.create = AsyncMock()
    repo.get_by_id = AsyncMock()
    repo.get_user_notifications = AsyncMock()
    repo.update_status = AsyncMock()
    repo.get_failed_notifications = AsyncMock()
    repo.count_user_notifications_today = AsyncMock()
    return repo


@pytest.fixture
def mock_preference_repository():
    """Mock user preference repository"""
    repo = Mock()
    repo.create = AsyncMock()
    repo.get_by_user_id = AsyncMock()
    repo.upsert = AsyncMock()
    repo.update = AsyncMock()
    return repo


@pytest.fixture
def mock_cache_adapter():
    """Mock cache adapter"""
    cache = Mock()
    cache.get = AsyncMock()
    cache.set = AsyncMock()
    cache.delete = AsyncMock()
    cache.exists = AsyncMock()
    cache.increment = AsyncMock()
    cache.expire = AsyncMock()
    return cache


@pytest.fixture
def mock_provider_factory():
    """Mock notification provider factory"""
    factory = Mock()
    provider = Mock()
    
    # Mock provider methods
    provider.send_email = AsyncMock(return_value=True)
    provider.send_sms = AsyncMock(return_value=True)
    provider.send_push = AsyncMock(return_value=True)
    
    factory.get_provider = Mock(return_value=provider)
    return factory


@pytest.fixture
def mock_circuit_breaker():
    """Mock circuit breaker"""
    breaker = Mock()
    breaker.is_open = Mock(return_value=False)
    breaker.is_closed = Mock(return_value=True)
    breaker.is_half_open = Mock(return_value=False)
    breaker.call = AsyncMock()
    breaker.record_failure = Mock()
    breaker.record_success = AsyncMock()
    breaker.get_stats = Mock(return_value={"state": "closed", "failure_count": 0})
    return breaker


@pytest.fixture
def mock_retry_policy():
    """Mock retry policy"""
    policy = Mock()
    policy.execute = AsyncMock()
    policy.get_stats = Mock(return_value={"total_attempts": 0, "successful_executions": 0})
    return policy


@pytest.fixture
def mock_event_publisher():
    """Mock event publisher"""
    publisher = Mock()
    publisher.publish_notification_requested = AsyncMock(return_value=True)
    publisher.publish_notification_sent = AsyncMock(return_value=True)
    publisher.publish_notification_failed = AsyncMock(return_value=True)
    publisher.close = AsyncMock()
    return publisher