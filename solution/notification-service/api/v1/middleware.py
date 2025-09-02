"""
Simple middleware functions for authentication, rate limiting, and logging.
"""
import time
import logging
from typing import Dict, Optional
from fastapi import HTTPException, status, Request
from fastapi.responses import JSONResponse

from core.models import UserContext
from utils.cache import RedisCache


logger = logging.getLogger(__name__)

# Rate limiting configuration
USER_RATE_LIMIT = 100  # requests per minute per user
GLOBAL_RATE_LIMIT = 1000  # requests per minute globally
WINDOW_SIZE = 60  # seconds


async def get_current_user_context(request: Request) -> UserContext:
    """Extract and validate user context from request"""
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header"
        )
    
    token = auth_header.split(" ")[1]
    
    if token == "invalid":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    
    return UserContext(
        user_id=123,
        email="user@example.com",
        phone_number="+1234567890",
        device_token="mock_device_token",
        timezone="UTC",
        is_active=True
    )


async def verify_api_key(api_key: str, admin_api_key: str) -> str:
    """Verify API key for admin endpoints"""
    if not api_key or api_key != admin_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )
    return api_key


async def check_rate_limit(cache: RedisCache, user_id: Optional[int] = None, endpoint: str = "") -> bool:
    """Check if request is within rate limits"""
    current_time = int(time.time())
    window = current_time // WINDOW_SIZE
    
    # Check user rate limit
    if user_id:
        user_key = f"rate_limit:user:{user_id}:{window}"
        try:
            user_requests = await cache.get(user_key) or 0
            if int(user_requests) >= USER_RATE_LIMIT:
                logger.warning(f"Rate limit exceeded for user {user_id}")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="User rate limit exceeded",
                    headers={"Retry-After": str(WINDOW_SIZE)}
                )
            
            await cache.increment(user_key)
            await cache.expire(user_key, WINDOW_SIZE)
            
        except Exception as e:
            logger.error(f"Rate limit check failed for user {user_id}: {e}")
    
    # Check global rate limit
    global_key = f"rate_limit:global:{window}"
    try:
        global_requests = await cache.get(global_key) or 0
        if int(global_requests) >= GLOBAL_RATE_LIMIT:
            logger.warning("Global rate limit exceeded")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Global rate limit exceeded",
                headers={"Retry-After": str(WINDOW_SIZE)}
            )
        
        await cache.increment(global_key)
        await cache.expire(global_key, WINDOW_SIZE)
        
    except Exception as e:
        logger.error(f"Global rate limit check failed: {e}")
    
    return True


async def get_rate_limit_headers(cache: RedisCache, user_id: Optional[int] = None) -> Dict[str, str]:
    """Get rate limit headers for response"""
    current_time = int(time.time())
    window = current_time // WINDOW_SIZE
    headers = {}
    
    try:
        if user_id:
            user_key = f"rate_limit:user:{user_id}:{window}"
            user_requests = await cache.get(user_key) or 0
            headers.update({
                "X-RateLimit-Limit-User": str(USER_RATE_LIMIT),
                "X-RateLimit-Remaining-User": str(max(0, USER_RATE_LIMIT - int(user_requests))),
                "X-RateLimit-Reset": str((window + 1) * WINDOW_SIZE)
            })
        
        global_key = f"rate_limit:global:{window}"
        global_requests = await cache.get(global_key) or 0
        headers.update({
            "X-RateLimit-Limit-Global": str(GLOBAL_RATE_LIMIT),
            "X-RateLimit-Remaining-Global": str(max(0, GLOBAL_RATE_LIMIT - int(global_requests)))
        })
        
    except Exception as e:
        logger.error(f"Failed to get rate limit headers: {e}")
    
    return headers


async def log_request(request: Request, start_time: float):
    """Log incoming request details"""
    logger.info(
        "Request started",
        extra={
            "method": request.method,
            "url": str(request.url),
            "user_agent": request.headers.get("user-agent"),
            "start_time": start_time
        }
    )


async def log_response(request: Request, response: JSONResponse, start_time: float):
    """Log response details"""
    duration = time.time() - start_time
    
    logger.info(
        "Request completed",
        extra={
            "method": request.method,
            "url": str(request.url),
            "status_code": response.status_code,
            "duration_ms": round(duration * 1000, 2)
        }
    )


async def log_error(request: Request, error: Exception, start_time: float):
    """Log error details"""
    duration = time.time() - start_time
    
    logger.error(
        "Request failed",
        extra={
            "method": request.method,
            "url": str(request.url),
            "error": str(error),
            "error_type": type(error).__name__,
            "duration_ms": round(duration * 1000, 2)
        }
    )