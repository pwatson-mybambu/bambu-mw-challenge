"""
Retry policy implementation with exponential backoff.
Handles transient failures with configurable retry strategies.
"""
import asyncio
import random
from typing import Callable, Any, Type, Tuple
from functools import wraps
import logging


logger = logging.getLogger(__name__)


class RetryExhaustedError(Exception):
    """Raised when all retry attempts are exhausted"""
    def __init__(self, message: str, last_exception: Exception):
        super().__init__(message)
        self.last_exception = last_exception


class RetryPolicy:
    """
    Configurable retry policy with exponential backoff and jitter.
    
    Features:
    - Exponential backoff with optional jitter
    - Configurable exception types to retry on
    - Maximum delay cap
    - Detailed logging of retry attempts
    """
    
    def __init__(
        self,
        max_attempts: int = 3,
        backoff_factor: float = 2.0,
        max_delay: float = 60.0,
        base_delay: float = 1.0,
        jitter: bool = True,
        retryable_exceptions: Tuple[Type[Exception], ...] = (Exception,)
    ):
        self.max_attempts = max_attempts
        self.backoff_factor = backoff_factor
        self.max_delay = max_delay
        self.base_delay = base_delay
        self.jitter = jitter
        self.retryable_exceptions = retryable_exceptions
    
    async def execute(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute function with retry logic.
        
        Args:
            func: Function to execute (can be sync or async)
            *args: Positional arguments for function
            **kwargs: Keyword arguments for function
            
        Returns:
            Result of successful function execution
            
        Raises:
            RetryExhaustedError: When all retry attempts are exhausted
        """
        last_exception = None
        
        for attempt in range(1, self.max_attempts + 1):
            try:
                logger.debug(f"Executing function {func.__name__}, attempt {attempt}/{self.max_attempts}")
                
                # Execute function (handle both sync and async)
                if asyncio.iscoroutinefunction(func):
                    result = await func(*args, **kwargs)
                else:
                    result = func(*args, **kwargs)
                
                # Success! Log and return
                if attempt > 1:
                    logger.info(f"Function {func.__name__} succeeded on attempt {attempt}")
                
                return result
                
            except Exception as e:
                last_exception = e
                
                # Check if this exception type should be retried
                if not isinstance(e, self.retryable_exceptions):
                    logger.warning(f"Non-retryable exception in {func.__name__}: {type(e).__name__}: {e}")
                    raise e
                
                # If this is the last attempt, don't wait
                if attempt == self.max_attempts:
                    break
                
                # Calculate delay with exponential backoff
                delay = self._calculate_delay(attempt)
                
                logger.warning(
                    f"Function {func.__name__} failed on attempt {attempt}/{self.max_attempts}. "
                    f"Error: {type(e).__name__}: {e}. Retrying in {delay:.2f}s..."
                )
                
                # Wait before retry
                await asyncio.sleep(delay)
        
        # All attempts exhausted
        error_msg = (
            f"Function {func.__name__} failed after {self.max_attempts} attempts. "
            f"Last error: {type(last_exception).__name__}: {last_exception}"
        )
        
        logger.error(error_msg)
        raise RetryExhaustedError(error_msg, last_exception)
    
    def _calculate_delay(self, attempt: int) -> float:
        """
        Calculate delay for given attempt using exponential backoff.
        
        Args:
            attempt: Current attempt number (1-based)
            
        Returns:
            Delay in seconds
        """
        # Exponential backoff: base_delay * (backoff_factor ^ (attempt - 1))
        delay = self.base_delay * (self.backoff_factor ** (attempt - 1))
        
        # Apply maximum delay cap
        delay = min(delay, self.max_delay)
        
        # Add jitter to prevent thundering herd
        if self.jitter:
            # Add up to 20% random jitter
            jitter_amount = delay * 0.2 * random.random()
            delay += jitter_amount
        
        return delay


def retry(
    max_attempts: int = 3,
    backoff_factor: float = 2.0,
    max_delay: float = 60.0,
    base_delay: float = 1.0,
    jitter: bool = True,
    retryable_exceptions: Tuple[Type[Exception], ...] = (Exception,)
):
    """
    Decorator for adding retry logic to functions.
    
    Usage:
        @retry(max_attempts=3, backoff_factor=2)
        async def unreliable_function():
            # Some unreliable operation
            pass
    """
    def decorator(func: Callable) -> Callable:
        retry_policy = RetryPolicy(
            max_attempts=max_attempts,
            backoff_factor=backoff_factor,
            max_delay=max_delay,
            base_delay=base_delay,
            jitter=jitter,
            retryable_exceptions=retryable_exceptions
        )
        
        if asyncio.iscoroutinefunction(func):
            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                return await retry_policy.execute(func, *args, **kwargs)
            return async_wrapper
        else:
            @wraps(func)
            async def sync_wrapper(*args, **kwargs):
                return await retry_policy.execute(func, *args, **kwargs)
            return sync_wrapper
    
    return decorator


class AdvancedRetryPolicy(RetryPolicy):
    """
    Advanced retry policy with additional features.
    
    Features:
    - Custom retry conditions based on exception or result
    - Success conditions
    - Retry statistics tracking
    """
    
    def __init__(
        self,
        should_retry: Callable[[Exception], bool] = None,
        success_condition: Callable[[Any], bool] = None,
        **kwargs
    ):
        super().__init__(**kwargs)
        self.should_retry = should_retry
        self.success_condition = success_condition
        self.stats = {
            "total_attempts": 0,
            "successful_executions": 0,
            "failed_executions": 0,
            "retry_attempts": 0
        }
    
    async def execute(self, func: Callable, *args, **kwargs) -> Any:
        """Execute with advanced retry logic"""
        self.stats["total_attempts"] += 1
        last_exception = None
        
        for attempt in range(1, self.max_attempts + 1):
            try:
                # Execute function
                if asyncio.iscoroutinefunction(func):
                    result = await func(*args, **kwargs)
                else:
                    result = func(*args, **kwargs)
                
                # Check success condition if provided
                if self.success_condition and not self.success_condition(result):
                    raise Exception("Success condition not met")
                
                # Success!
                self.stats["successful_executions"] += 1
                if attempt > 1:
                    self.stats["retry_attempts"] += attempt - 1
                
                return result
                
            except Exception as e:
                last_exception = e
                
                # Custom retry condition check
                if self.should_retry and not self.should_retry(e):
                    break
                
                # Default exception type check
                if not isinstance(e, self.retryable_exceptions):
                    break
                
                # If this is the last attempt, don't wait
                if attempt == self.max_attempts:
                    break
                
                # Wait before retry
                delay = self._calculate_delay(attempt)
                await asyncio.sleep(delay)
        
        # All attempts failed
        self.stats["failed_executions"] += 1
        self.stats["retry_attempts"] += self.max_attempts - 1
        
        error_msg = f"Function {func.__name__} failed after {self.max_attempts} attempts"
        raise RetryExhaustedError(error_msg, last_exception)
    
    def get_stats(self) -> dict:
        """Get retry statistics"""
        return self.stats.copy()
    
    def reset_stats(self):
        """Reset retry statistics"""
        self.stats = {
            "total_attempts": 0,
            "successful_executions": 0,
            "failed_executions": 0,
            "retry_attempts": 0
        }