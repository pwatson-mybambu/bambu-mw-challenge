"""
Unit tests for Circuit Breaker implementation.
Tests all states and transitions of the circuit breaker pattern.
"""
import asyncio
import pytest

from utils.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerOpenError
)


class TestCircuitBreaker:
    """Test cases for CircuitBreaker class"""
    
    @pytest.fixture
    def circuit_breaker(self):
        """Create circuit breaker with test settings"""
        return CircuitBreaker(
            failure_threshold=2,
            timeout=1,  # 1 second for faster tests
            half_open_attempts=2,
            success_threshold=2
        )
    
    @pytest.mark.asyncio
    async def test_circuit_breaker_starts_closed(self, circuit_breaker):
        """Test that circuit breaker starts in closed state"""
        assert circuit_breaker.is_closed()
        assert not circuit_breaker.is_open()
        assert not circuit_breaker.is_half_open()
    
    @pytest.mark.asyncio
    async def test_successful_calls_pass_through(self, circuit_breaker):
        """Test that successful calls pass through when closed"""
        async def successful_function():
            return "success"
        
        result = await circuit_breaker.call(successful_function)
        assert result == "success"
        assert circuit_breaker.is_closed()
    
    @pytest.mark.asyncio
    async def test_circuit_opens_after_failures(self, circuit_breaker):
        """Test that circuit opens after exceeding failure threshold"""
        async def failing_function():
            raise Exception("Service unavailable")
        
        # First failure - should still be closed
        with pytest.raises(Exception, match="Service unavailable"):
            await circuit_breaker.call(failing_function)
        assert circuit_breaker.is_closed()
        
        # Second failure - should open circuit
        with pytest.raises(Exception, match="Service unavailable"):
            await circuit_breaker.call(failing_function)
        assert circuit_breaker.is_open()
    
    @pytest.mark.asyncio
    async def test_circuit_fails_fast_when_open(self, circuit_breaker):
        """Test that calls fail fast when circuit is open"""
        # Force circuit to open state
        await circuit_breaker.force_open()
        
        async def any_function():
            return "should not execute"
        
        with pytest.raises(CircuitBreakerOpenError):
            await circuit_breaker.call(any_function)
    
    @pytest.mark.asyncio
    async def test_circuit_transitions_to_half_open(self, circuit_breaker):
        """Test transition from open to half-open after timeout"""
        # Force circuit open
        await circuit_breaker.force_open()
        assert circuit_breaker.is_open()
        
        # Wait for timeout
        await asyncio.sleep(1.1)
        
        # Next call should transition to half-open
        async def test_function():
            return "testing"
        
        result = await circuit_breaker.call(test_function)
        assert result == "testing"
        assert circuit_breaker.is_half_open()
    
    @pytest.mark.asyncio
    async def test_half_open_success_closes_circuit(self, circuit_breaker):
        """Test that successful calls in half-open state close the circuit"""
        # Set up half-open state
        await circuit_breaker.force_open()
        await asyncio.sleep(1.1)
        
        async def successful_function():
            return "success"
        
        # First successful call in half-open
        result1 = await circuit_breaker.call(successful_function)
        assert result1 == "success"
        assert circuit_breaker.is_half_open()
        
        # Second successful call should close circuit
        result2 = await circuit_breaker.call(successful_function)
        assert result2 == "success"
        assert circuit_breaker.is_closed()
    
    @pytest.mark.asyncio
    async def test_half_open_failure_reopens_circuit(self, circuit_breaker):
        """Test that failure in half-open state reopens the circuit"""
        # Set up half-open state
        await circuit_breaker.force_open()
        await asyncio.sleep(1.1)
        
        async def failing_function():
            raise Exception("Still failing")
        
        # Failure in half-open should reopen circuit
        with pytest.raises(Exception, match="Still failing"):
            await circuit_breaker.call(failing_function)
        assert circuit_breaker.is_open()
    
    @pytest.mark.asyncio
    async def test_half_open_attempt_limit(self):
        """Test that half-open state limits concurrent attempts"""
        # Create circuit breaker with limit of 1 attempt in half-open state
        circuit_breaker = CircuitBreaker(
            failure_threshold=2,
            timeout=1,
            half_open_attempts=1,
            success_threshold=2
        )
        
        # Set up half-open state
        await circuit_breaker.force_open()
        await asyncio.sleep(1.1)
        
        # Make one call to enter half-open
        async def slow_function():
            await asyncio.sleep(0.1)
            return "slow"
        
        task1 = asyncio.create_task(circuit_breaker.call(slow_function))
        
        # Give first task a moment to increment the counter
        await asyncio.sleep(0.01)
        
        # Second call should fail due to limit
        with pytest.raises(CircuitBreakerOpenError, match="Half-open attempt limit exceeded"):
            await circuit_breaker.call(slow_function)
        
        # Wait for first task to complete
        result = await task1
        assert result == "slow"
    
    @pytest.mark.asyncio
    async def test_circuit_breaker_stats(self, circuit_breaker):
        """Test circuit breaker statistics"""
        stats = circuit_breaker.get_stats()
        assert stats["state"] == "closed"
        assert stats["failure_count"] == 0
        assert stats["success_count"] == 0
        
        # Make some failures
        async def failing_function():
            raise Exception("Test failure")
        
        with pytest.raises(Exception):
            await circuit_breaker.call(failing_function)
        
        stats = circuit_breaker.get_stats()
        assert stats["failure_count"] == 1
        assert stats["failure_threshold"] == 2
    
    @pytest.mark.asyncio
    async def test_force_close_resets_circuit(self, circuit_breaker):
        """Test force close functionality"""
        # Open circuit
        await circuit_breaker.force_open()
        assert circuit_breaker.is_open()
        
        # Force close
        await circuit_breaker.force_close()
        assert circuit_breaker.is_closed()
        
        # Should work normally
        async def test_function():
            return "working"
        
        result = await circuit_breaker.call(test_function)
        assert result == "working"



@pytest.mark.asyncio
async def test_circuit_breaker_with_sync_function():
    """Test circuit breaker with synchronous function"""
    cb = CircuitBreaker(failure_threshold=1, timeout=1)
    
    def sync_function():
        return "sync_result"
    
    result = await cb.call(sync_function)
    assert result == "sync_result"


@pytest.mark.asyncio
async def test_circuit_breaker_concurrent_calls():
    """Test circuit breaker behavior with concurrent calls"""
    cb = CircuitBreaker(failure_threshold=2, timeout=1)
    
    async def slow_failing_function():
        await asyncio.sleep(0.1)
        raise Exception("Concurrent failure")
    
    # Make concurrent calls that will fail
    tasks = [
        asyncio.create_task(cb.call(slow_failing_function))
        for _ in range(3)
    ]
    
    # All should fail, but circuit should only open after threshold
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # All should be exceptions
    for result in results:
        assert isinstance(result, Exception)
    
    # Circuit should be open now
    assert cb.is_open()