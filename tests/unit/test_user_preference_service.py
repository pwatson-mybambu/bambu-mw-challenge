"""
Unit tests for the UserPreferenceService class.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from core.models import UserPreference
from core.services import UserPreferenceService


@pytest.mark.asyncio
async def test_get_user_preferences(db_session, user_preference_repo, sample_user_preference):
    """Test getting user preferences."""
    # Create a service with mocked dependencies
    service = UserPreferenceService(db_session)
    service.preference_repo = user_preference_repo
    
    # Get the user preferences
    preferences = await service.get_user_preferences(sample_user_preference.user_id)
    
    # Verify the result
    assert preferences is not None
    assert preferences.id == sample_user_preference.id
    assert preferences.user_id == sample_user_preference.user_id
    assert preferences.email_enabled == sample_user_preference.email_enabled
    assert preferences.sms_enabled == sample_user_preference.sms_enabled
    assert preferences.push_enabled == sample_user_preference.push_enabled


@pytest.mark.asyncio
async def test_get_user_preferences_not_found(db_session, user_preference_repo):
    """Test getting user preferences when they don't exist."""
    # Create a service with mocked dependencies
    service = UserPreferenceService(db_session)
    service.preference_repo = user_preference_repo
    
    # Get the user preferences for a non-existent user
    preferences = await service.get_user_preferences(999)
    
    # Verify the result
    assert preferences is None


@pytest.mark.asyncio
async def test_update_user_preferences_existing(db_session, user_preference_repo, sample_user_preference, mock_event_publisher):
    """Test updating existing user preferences."""
    # Create a service with mocked dependencies
    service = UserPreferenceService(db_session)
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher
    
    # Update the user preferences
    preference_data = {
        "email_enabled": False,
        "sms_enabled": True,
        "push_enabled": False
    }
    preferences = await service.update_user_preferences(sample_user_preference.user_id, preference_data)
    
    # Verify the result
    assert preferences is not None
    assert preferences.id == sample_user_preference.id
    assert preferences.user_id == sample_user_preference.user_id
    assert preferences.email_enabled == preference_data["email_enabled"]
    assert preferences.sms_enabled == preference_data["sms_enabled"]
    assert preferences.push_enabled == preference_data["push_enabled"]
    
    # Verify an event was published
    assert len(mock_event_publisher.published_events) == 1
    assert mock_event_publisher.published_events[0]["routing_key"] == "preference.updated"
    assert mock_event_publisher.published_events[0]["payload"]["user_id"] == sample_user_preference.user_id
    assert mock_event_publisher.published_events[0]["payload"]["email_enabled"] == preference_data["email_enabled"]
    assert mock_event_publisher.published_events[0]["payload"]["sms_enabled"] == preference_data["sms_enabled"]
    assert mock_event_publisher.published_events[0]["payload"]["push_enabled"] == preference_data["push_enabled"]


@pytest.mark.asyncio
async def test_update_user_preferences_new(db_session, user_preference_repo, mock_event_publisher):
    """Test creating new user preferences."""
    # Create a service with mocked dependencies
    service = UserPreferenceService(db_session)
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher
    
    # Create new user preferences
    user_id = 999
    preference_data = {
        "email_enabled": True,
        "sms_enabled": False,
        "push_enabled": True,
        "quiet_hours_start": "22:00:00",
        "quiet_hours_end": "06:00:00"
    }
    preferences = await service.update_user_preferences(user_id, preference_data)
    
    # Verify the result
    assert preferences is not None
    assert preferences.user_id == user_id
    assert preferences.email_enabled == preference_data["email_enabled"]
    assert preferences.sms_enabled == preference_data["sms_enabled"]
    assert preferences.push_enabled == preference_data["push_enabled"]
    assert preferences.quiet_hours_start is not None
    assert preferences.quiet_hours_end is not None
    
    # Verify an event was published
    assert len(mock_event_publisher.published_events) == 1
    assert mock_event_publisher.published_events[0]["routing_key"] == "preference.updated"
    assert mock_event_publisher.published_events[0]["payload"]["user_id"] == user_id
    assert mock_event_publisher.published_events[0]["payload"]["email_enabled"] == preference_data["email_enabled"]
    assert mock_event_publisher.published_events[0]["payload"]["sms_enabled"] == preference_data["sms_enabled"]
    assert mock_event_publisher.published_events[0]["payload"]["push_enabled"] == preference_data["push_enabled"]


@pytest.mark.asyncio
async def test_update_user_preferences_partial(db_session, user_preference_repo, sample_user_preference, mock_event_publisher):
    """Test partially updating user preferences."""
    # Create a service with mocked dependencies
    service = UserPreferenceService(db_session)
    service.preference_repo = user_preference_repo
    service.publisher = mock_event_publisher
    
    # Update only one preference
    preference_data = {
        "email_enabled": False
    }
    preferences = await service.update_user_preferences(sample_user_preference.user_id, preference_data)
    
    # Verify the result
    assert preferences is not None
    assert preferences.id == sample_user_preference.id
    assert preferences.user_id == sample_user_preference.user_id
    assert preferences.email_enabled == preference_data["email_enabled"]
    assert preferences.sms_enabled == sample_user_preference.sms_enabled  # Unchanged
    assert preferences.push_enabled == sample_user_preference.push_enabled  # Unchanged
    
    # Verify an event was published
    assert len(mock_event_publisher.published_events) == 1
    assert mock_event_publisher.published_events[0]["routing_key"] == "preference.updated"
    assert mock_event_publisher.published_events[0]["payload"]["user_id"] == sample_user_preference.user_id
    assert mock_event_publisher.published_events[0]["payload"]["email_enabled"] == preference_data["email_enabled"]