"""
Unit tests for the CircuitBreaker class.
"""

import asyncio
import pytest
from datetime import datetime, timedelta
from fastapi import HTTPException

from core.services import CircuitBreaker


@pytest.mark.asyncio
async def test_circuit_breaker_success():
    """Test that the circuit breaker allows successful calls."""
    circuit_breaker = CircuitBreaker()
    
    async def success_func():
        return "success"
    
    result = await circuit_breaker.execute(success_func)
    assert result == "success"
    assert circuit_breaker.state == "closed"
    assert circuit_breaker.failures == 0


@pytest.mark.asyncio
async def test_circuit_breaker_failure():
    """Test that the circuit breaker tracks failures."""
    circuit_breaker = CircuitBreaker(failure_threshold=3)
    
    async def failure_func():
        raise ValueError("test failure")
    
    # First failure
    with pytest.raises(HTTPException) as exc_info:
        await circuit_breaker.execute(failure_func)
    
    assert exc_info.value.status_code == 500
    assert "test failure" in exc_info.value.detail
    assert circuit_breaker.state == "closed"
    assert circuit_breaker.failures == 1
    
    # Second failure
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "closed"
    assert circuit_breaker.failures == 2
    
    # Third failure - should open the circuit
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "open"
    assert circuit_breaker.failures == 3


@pytest.mark.asyncio
async def test_circuit_breaker_open_rejection():
    """Test that the circuit breaker rejects calls when open."""
    circuit_breaker = CircuitBreaker(failure_threshold=1, timeout=60)
    
    async def failure_func():
        raise ValueError("test failure")
    
    # Open the circuit
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "open"
    
    # Try to call when circuit is open
    with pytest.raises(HTTPException) as exc_info:
        await circuit_breaker.execute(lambda: None)
    
    assert exc_info.value.status_code == 503
    assert "Service temporarily unavailable" in exc_info.value.detail


@pytest.mark.asyncio
async def test_circuit_breaker_half_open():
    """Test that the circuit breaker transitions to half-open after timeout."""
    circuit_breaker = CircuitBreaker(failure_threshold=1, timeout=1)
    
    async def failure_func():
        raise ValueError("test failure")
    
    # Open the circuit
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "open"
    
    # Manually set the last failure time to be older than the timeout
    circuit_breaker.last_failure_time = datetime.utcnow() - timedelta(seconds=2)
    
    # Next call should transition to half-open
    async def success_func():
        return "success"
    
    result = await circuit_breaker.execute(success_func)
    assert result == "success"
    assert circuit_breaker.state == "closed"  # Success in half-open closes the circuit


@pytest.mark.asyncio
async def test_circuit_breaker_half_open_failure():
    """Test that the circuit breaker remains open after failure in half-open state."""
    circuit_breaker = CircuitBreaker(failure_threshold=1, timeout=1, half_open_attempts=1)
    
    async def failure_func():
        raise ValueError("test failure")
    
    # Open the circuit
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "open"
    
    # Manually set the last failure time to be older than the timeout
    circuit_breaker.last_failure_time = datetime.utcnow() - timedelta(seconds=2)
    
    # Next call should transition to half-open but fail
    with pytest.raises(HTTPException):
        await circuit_breaker.execute(failure_func)
    
    assert circuit_breaker.state == "half-open"
    assert circuit_breaker.half_open_count == 1
    
    # Next call should be rejected due to max half-open attempts
    with pytest.raises(HTTPException) as exc_info:
        await circuit_breaker.execute(failure_func)
    
    assert exc_info.value.status_code == 503
    assert "Service temporarily unavailable" in exc_info.value.detail