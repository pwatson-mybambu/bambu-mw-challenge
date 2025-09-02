"""
Circuit Breaker pattern implementation.
Prevents cascading failures when external services are down.
"""
import asyncio
import time
from enum import Enum
from typing import Callable, Any
import logging


logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Circuit is open, failing fast
    HALF_OPEN = "half_open"  # Testing if service is back up


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open"""
    pass


class CircuitBreaker:
    """
    Circuit breaker implementation with configurable thresholds.
    
    States:
    - CLOSED: Normal operation, requests pass through
    - OPEN: Circuit is open, requests fail immediately  
    - HALF_OPEN: Limited requests allowed to test if service recovered
    """
    
    def __init__(
        self,
        failure_threshold: int = 5,
        timeout: int = 60,
        half_open_attempts: int = 3,
        success_threshold: int = 2
    ):
        self.failure_threshold = failure_threshold
        self.timeout = timeout  # seconds
        self.half_open_attempts = half_open_attempts
        self.success_threshold = success_threshold
        
        # State tracking
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time = None
        self.half_open_attempt_count = 0
        
        # Thread safety
        self._lock = asyncio.Lock()
    
    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute function through circuit breaker.
        Raises CircuitBreakerOpenError if circuit is open.
        """
        async with self._lock:
            await self._check_state()
            
            if self.state == CircuitState.OPEN:
                raise CircuitBreakerOpenError("Circuit breaker is open")
            
            if self.state == CircuitState.HALF_OPEN:
                if self.half_open_attempt_count >= self.half_open_attempts:
                    raise CircuitBreakerOpenError("Half-open attempt limit exceeded")
                self.half_open_attempt_count += 1
        
        try:
            result = await func(*args, **kwargs) if asyncio.iscoroutinefunction(func) else func(*args, **kwargs)
            await self._record_success()
            return result
            
        except Exception as e:
            await self._record_failure()
            raise e
    
    async def _check_state(self):
        """Check and update circuit breaker state based on current conditions"""
        if self.state == CircuitState.OPEN:
            if self._should_attempt_reset():
                self.state = CircuitState.HALF_OPEN
                self.half_open_attempt_count = 0
                self.success_count = 0
                logger.info("Circuit breaker transitioning to HALF_OPEN")
    
    async def _record_success(self):
        """Record successful operation"""
        async with self._lock:
            if self.state == CircuitState.HALF_OPEN:
                self.success_count += 1
                if self.success_count >= self.success_threshold:
                    self._reset()
                    logger.info("Circuit breaker CLOSED after successful recovery")
            elif self.state == CircuitState.CLOSED:
                # Reset failure count on success
                self.failure_count = 0
    
    async def _record_failure(self):
        """Record failed operation"""
        async with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()
            
            if self.state == CircuitState.HALF_OPEN:
                # Failure during half-open, go back to open
                self.state = CircuitState.OPEN
                logger.warning("Circuit breaker OPENED due to failure during half-open state")
            elif self.state == CircuitState.CLOSED and self.failure_count >= self.failure_threshold:
                # Too many failures, open the circuit
                self.state = CircuitState.OPEN
                logger.warning(f"Circuit breaker OPENED due to {self.failure_count} failures")
    
    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset"""
        if self.last_failure_time is None:
            return True
        return time.time() - self.last_failure_time >= self.timeout
    
    def _reset(self):
        """Reset circuit breaker to closed state"""
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.half_open_attempt_count = 0
    
    def is_open(self) -> bool:
        """Check if circuit breaker is open"""
        return self.state == CircuitState.OPEN
    
    def is_half_open(self) -> bool:
        """Check if circuit breaker is half open"""
        return self.state == CircuitState.HALF_OPEN
    
    def is_closed(self) -> bool:
        """Check if circuit breaker is closed"""
        return self.state == CircuitState.CLOSED
    
    def get_stats(self) -> dict:
        """Get current circuit breaker statistics"""
        return {
            "state": self.state.value,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "half_open_attempts": self.half_open_attempt_count,
            "last_failure_time": self.last_failure_time,
            "failure_threshold": self.failure_threshold,
            "timeout": self.timeout
        }
    
    async def force_open(self):
        """Force circuit breaker to open state (for testing)"""
        async with self._lock:
            self.state = CircuitState.OPEN
            self.last_failure_time = time.time()
            logger.warning("Circuit breaker forcibly opened")
    
    async def force_close(self):
        """Force circuit breaker to close state (for testing)"""
        async with self._lock:
            self._reset()
            logger.info("Circuit breaker forcibly closed")