"""
Redis cache implementation for notification service.
Direct Redis operations without abstraction layer.
"""
import json
from typing import Any, Optional
import logging

try:
    import redis.asyncio as redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False


logger = logging.getLogger(__name__)


class RedisCache:
    """Redis cache implementation"""
    
    def __init__(self, redis_url: str):
        if not REDIS_AVAILABLE:
            raise ImportError("Redis is not available. Install with: pip install redis")
        self.redis_url = redis_url
        self._pool = None
        self._client = None
    
    @classmethod
    def from_redis_client(cls, client):
        """Create RedisCache instance from existing Redis client (useful for testing with fakeredis)"""
        instance = cls.__new__(cls)
        instance.redis_url = None
        instance._pool = None
        instance._client = client
        return instance
    
    async def _get_client(self):
        """Get Redis client with connection pooling"""
        if self._client is None:
            self._pool = redis.ConnectionPool.from_url(self.redis_url)
            self._client = redis.Redis(connection_pool=self._pool)
        return self._client
    
    async def get(self, key: str) -> Optional[Any]:
        """Get value from Redis cache"""
        try:
            client = await self._get_client()
            value = await client.get(key)
            
            if value is None:
                return None
            
            # Try to deserialize JSON, fallback to string
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value.decode('utf-8') if isinstance(value, bytes) else value
                
        except Exception as e:
            logger.error(f"Failed to get cache key {key}: {e}")
            return None
    
    async def set(self, key: str, value: Any, ttl: int = None) -> bool:
        """Set value in Redis cache"""
        try:
            client = await self._get_client()
            
            # Serialize value to JSON if it's not a string/bytes
            if isinstance(value, (dict, list, tuple, bool, int, float)):
                serialized_value = json.dumps(value)
            elif isinstance(value, str):
                serialized_value = value
            else:
                serialized_value = str(value)
            
            if ttl:
                result = await client.setex(key, ttl, serialized_value)
            else:
                result = await client.set(key, serialized_value)
            
            return bool(result)
            
        except Exception as e:
            logger.error(f"Failed to set cache key {key}: {e}")
            return False
    
    async def delete(self, key: str) -> bool:
        """Delete key from Redis cache"""
        try:
            client = await self._get_client()
            result = await client.delete(key)
            return result > 0
            
        except Exception as e:
            logger.error(f"Failed to delete cache key {key}: {e}")
            return False
    
    async def exists(self, key: str) -> bool:
        """Check if key exists in Redis cache"""
        try:
            client = await self._get_client()
            result = await client.exists(key)
            return result > 0
            
        except Exception as e:
            logger.error(f"Failed to check cache key {key}: {e}")
            return False
    
    async def increment(self, key: str, amount: int = 1) -> int:
        """Increment numeric value in Redis cache"""
        try:
            client = await self._get_client()
            return await client.incrby(key, amount)
            
        except Exception as e:
            logger.error(f"Failed to increment cache key {key}: {e}")
            raise
    
    async def expire(self, key: str, ttl: int) -> bool:
        """Set expiration time for key in Redis"""
        try:
            client = await self._get_client()
            result = await client.expire(key, ttl)
            return bool(result)
            
        except Exception as e:
            logger.error(f"Failed to set expiry for cache key {key}: {e}")
            return False
    
    async def close(self):
        """Close Redis connection"""
        if self._client:
            await self._client.close()
        if self._pool:
            await self._pool.disconnect()


# For testing, use fakeredis library:
# import fakeredis.aioredis
# fake_redis = fakeredis.aioredis.FakeRedis()
# cache = RedisCache.from_redis_client(fake_redis)