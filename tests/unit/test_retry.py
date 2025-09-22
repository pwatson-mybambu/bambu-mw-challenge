"""
Unit tests for the retry decorator.
"""

import asyncio
import pytest
from unittest.mock import MagicMock, patch

from core.services import retry
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_retry_success_first_attempt():
    """Test that the retry decorator returns the result on first success."""
    mock_func = MagicMock()
    mock_func.return_value = asyncio.Future()
    mock_func.return_value.set_result("success")
    
    decorated = retry()(mock_func)
    result = await decorated()
    
    assert result == "success"
    mock_func.assert_called_once()


@pytest.mark.asyncio
async def test_retry_success_after_failure():
    """Test that the retry decorator retries after failure and succeeds."""
    mock_func = MagicMock()
    
    # First call raises an exception, second call succeeds
    first_call = asyncio.Future()
    first_call.set_exception(ValueError("test failure"))
    
    second_call = asyncio.Future()
    second_call.set_result("success")
    
    mock_func.side_effect = [first_call, second_call]
    
    decorated = retry(max_attempts=2, backoff_factor=0)(mock_func)
    result = await decorated()
    
    assert result == "success"
    assert mock_func.call_count == 2


@pytest.mark.asyncio
async def test_retry_all_attempts_fail():
    """Test that the retry decorator raises the last exception after all attempts fail."""
    mock_func = MagicMock()
    
    # All calls raise exceptions
    first_call = asyncio.Future()
    first_call.set_exception(ValueError("first failure"))
    
    second_call = asyncio.Future()
    second_call.set_exception(ValueError("second failure"))
    
    third_call = asyncio.Future()
    third_call.set_exception(ValueError("third failure"))
    
    mock_func.side_effect = [first_call, second_call, third_call]
    
    decorated = retry(max_attempts=3, backoff_factor=0)(mock_func)
    
    with pytest.raises(ValueError) as exc_info:
        await decorated()
    
    assert "third failure" in str(exc_info.value)
    assert mock_func.call_count == 3


@pytest.mark.asyncio
async def test_retry_with_session_rollback():
    """Test that the retry decorator rolls back the session on failure."""
    # Create a mock session with a rollback method
    mock_session = MagicMock(spec=AsyncSession)
    mock_rollback = MagicMock()
    mock_rollback.return_value = asyncio.Future()
    mock_rollback.return_value.set_result(None)
    mock_session.rollback = mock_rollback
    
    # Create a mock service with the session
    mock_service = MagicMock()
    mock_service.session = mock_session
    
    # Create a function that raises an exception
    async def failing_func(service):
        raise ValueError("test failure")
    
    # Decorate the function
    decorated = retry(max_attempts=2, backoff_factor=0)(failing_func)
    
    # Call the decorated function
    with pytest.raises(ValueError):
        await decorated(mock_service)
    
    # Verify that rollback was called
    mock_rollback.assert_called()


@pytest.mark.asyncio
async def test_retry_backoff():
    """Test that the retry decorator applies exponential backoff."""
    mock_func = MagicMock()
    
    # All calls raise exceptions
    first_call = asyncio.Future()
    first_call.set_exception(ValueError("first failure"))
    
    second_call = asyncio.Future()
    second_call.set_exception(ValueError("second failure"))
    
    mock_func.side_effect = [first_call, second_call]
    
    # Patch asyncio.sleep to track calls
    with patch('asyncio.sleep') as mock_sleep:
        mock_sleep.return_value = asyncio.Future()
        mock_sleep.return_value.set_result(None)
        
        decorated = retry(max_attempts=2, backoff_factor=2)(mock_func)
        
        with pytest.raises(ValueError):
            await decorated()
        
        # Verify that sleep was called with the correct delay
        mock_sleep.assert_called_once_with(1 * 2)  # 1 (initial delay) * 2 (backoff factor)