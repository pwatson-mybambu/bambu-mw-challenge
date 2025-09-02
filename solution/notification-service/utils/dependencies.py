"""
Simple service creation functions for FastAPI.
Direct instantiation without complex dependency injection.
"""
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.services import NotificationService
from core.repositories import (
    NotificationTemplateRepository,
    NotificationLogRepository,
    UserPreferenceRepository
)
from core.models import UserContext
from database.connection import get_db_session
from utils.cache import RedisCache
from utils.circuit_breaker import CircuitBreaker
from utils.retry import RetryPolicy
from utils.config import get_settings


# Singleton instances to avoid creating new connections on every request
_cache_instance = None
_circuit_breaker_instance = None
_retry_policy_instance = None


def get_cache() -> RedisCache:
    """Get singleton Redis cache instance"""
    global _cache_instance
    if _cache_instance is None:
        settings = get_settings()
        _cache_instance = RedisCache(settings.redis_url)
    return _cache_instance


def get_circuit_breaker() -> CircuitBreaker:
    """Get singleton circuit breaker instance"""
    global _circuit_breaker_instance
    if _circuit_breaker_instance is None:
        _circuit_breaker_instance = CircuitBreaker(failure_threshold=5, timeout=60)
    return _circuit_breaker_instance


def get_retry_policy() -> RetryPolicy:
    """Get singleton retry policy instance"""
    global _retry_policy_instance
    if _retry_policy_instance is None:
        _retry_policy_instance = RetryPolicy()
    return _retry_policy_instance


def get_notification_service(
    db: AsyncSession = Depends(get_db_session),
    cache: RedisCache = Depends(get_cache),
    circuit_breaker: CircuitBreaker = Depends(get_circuit_breaker),
    retry_policy: RetryPolicy = Depends(get_retry_policy)
) -> NotificationService:
    """Create notification service with singleton dependencies"""
    # Create repositories (these are lightweight and can be created per request)
    template_repo = NotificationTemplateRepository(db)
    log_repo = NotificationLogRepository(db)
    preference_repo = UserPreferenceRepository(db)
    
    return NotificationService(
        template_repository=template_repo,
        log_repository=log_repo,
        preference_repository=preference_repo,
        cache=cache,
        circuit_breaker=circuit_breaker,
        retry_policy=retry_policy
    )


def get_current_user_context() -> UserContext:
    """Get current user context - simplified mock for demo"""
    return UserContext(
        user_id=123,
        email="user@example.com", 
        phone_number="+1234567890",
        device_token="device_token_123",
        timezone="UTC",
        is_active=True
    )